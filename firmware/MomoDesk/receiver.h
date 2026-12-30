#pragma once
#include <ArduinoJson.h>
#include <stdint.h>
#include <string.h>

namespace momo {
enum State { Running, Completed, Waiting, Failed, Idle, Offline, Stopped, Unknown, Connecting };
enum Page { Codex, Performance, Unread };

enum Power { Unspecified, Charging, AC, OnBattery };

struct Frame {
  State state = Connecting;
  Page page = Codex;
  bool neon = false, demo = false, light = true;
  uint8_t brightness = 40;
  uint32_t seq = 0, active = 0, waiting = 0;
  int32_t completed = -1; // 旧版 v1 快照没有批次统计。
  char project[13] = {};
  int32_t elapsed = -1;
  Power power = Unspecified;
  uint32_t usedMiB = 0, totalMiB = 0;
  int8_t trend[30] = {};
  uint8_t samples = 0;
  int32_t metrics[3] = {-1,-1,-1}, apps[3] = {-1,-1,-1};
  char sid[9] = {}, notice[12] = {}, clock[6] = "--:--", id[8] = {};
};

inline bool number(JsonVariantConst v, uint32_t maxValue) {
  return v.is<uint32_t>() && v.as<uint32_t>() <= maxValue;
}
inline bool optional(JsonObjectConst obj, const char* key, int32_t& out, int32_t limit) {
  if (!obj.containsKey(key)) return false;
  auto v = obj[key];
  if (v.isNull()) { out = -1; return true; }
  if (!number(v,limit)) return false;
  out = v.as<int32_t>();
  return true;
}
inline bool tag(JsonVariantConst v, char prefix, char* dest, size_t maxSize) {
  const char* s = v.as<const char*>();
  if (!s || s[0]!=prefix || !s[1] || strlen(s)>=maxSize ||
      strspn(s+1,"0123456789")!=strlen(s+1)) return false;
  strcpy(dest,s);
  return true;
}

// 防止宽松解析器接受非 UTF-8、裸键、NUL 或对象后拼接的垃圾。
// 对照解析后的键数，拒绝 JSON 库会覆盖的重复键。
inline int keyCount(const char* s, size_t n) {
  bool quoted=false;
  int count=0;
  for (size_t i=0;i<n;i++) {
    uint8_t c=s[i];
    if (c>=128) {
      int extra=c>=0xc2 && c<=0xdf ? 1 : c>=0xe0 && c<=0xef ? 2 :
                c>=0xf0 && c<=0xf4 ? 3 : 0;
      if (!quoted || !extra || i+extra>=n) return -1;
      uint8_t next=s[i+1];
      if ((c==0xe0 && next<0xa0) || (c==0xed && next>=0xa0) ||
          (c==0xf0 && next<0x90) || (c==0xf4 && next>=0x90)) return -1;
      while (extra--) if ((s[++i]&0xc0)!=0x80) return -1;
    } else if (c=='"') quoted=!quoted;
    else if (quoted) {
      if (c<32) return -1;
      if (c=='\\') {
        if (++i>=n || !s[i] || (i+5<=n && !memcmp(s+i,"u0000",5))) return -1;
      }
    } else if (c==':') {
      size_t j=i;
      while (j && strchr(" \t\r",s[j-1])) --j;
      if (!j || s[j-1]!='"') return -1;
      count++;
    } else if (!c || c=='\'') return -1;
  }
  return quoted ? -1 : count;
}
inline int keys(JsonVariantConst v) {
  int n=0;
  for (auto kv : v.as<JsonObjectConst>()) n+=1+keys(kv.value());
  for (auto child : v.as<JsonArrayConst>()) n+=keys(child);
  return n;
}

inline bool parse(char* s, size_t n, Frame& f) {
  static StaticJsonDocument<8192> doc;
  int count=keyCount(s,n);
  if (count<0) return false;
  // ArduinoJson 的流读取停在根对象结尾，检查其余字节。
  struct Reader {
    const char* p;
    const char* end;
    int read() { return p<end ? uint8_t(*p++) : -1; }
    size_t readBytes(char* dst, size_t size) {
      size_t i=0;
      while (i<size && p<end) dst[i++]=*p++;
      return i;
    }
  } reader{s,s+n};
  if (deserializeJson(doc,reader) || keys(doc.as<JsonVariantConst>())!=count) return false;
  while (reader.p<reader.end) if (!strchr(" \r\t",*reader.p++)) return false;
  JsonObjectConst o=doc.as<JsonObjectConst>(), t=o["task"];
  if (!number(o["v"],1) || o["v"]!=1 || o["type"]!="snapshot" ||
      !number(o["seq"],UINT32_MAX) || o["seq"]==0 ||
      !number(o["brightness"],100) || o["brightness"]<10) return false;
  const char* sid=o["sid"], *clock=o["clock"];
  if (!sid || strlen(sid)!=8 || strspn(sid,"0123456789abcdef")!=8 ||
      !clock || strlen(clock)!=5 || strspn(clock,"0123456789")!=2 ||
      clock[2]!=':' || strspn(clock+3,"0123456789")!=2 ||
      clock[0]>'2' || (clock[0]=='2' && clock[1]>'3') || clock[3]>'5') return false;
  strcpy(f.sid,sid); strcpy(f.clock,clock);
  if (o.containsKey("light")) {
    if (!o["light"].is<bool>()) return false;
    f.light=o["light"].as<bool>();
  }
  f.seq=o["seq"]; f.brightness=o["brightness"];
  f.demo=o["mode"]=="demo"; f.neon=o["pet"]=="neon";
  if ((!f.demo && o["mode"]!="live") || (!f.neon && o["pet"]!="cat")) return false;
  if (o["page"]=="performance") f.page=Performance;
  else if (o["page"]=="unread") f.page=Unread;
  else if (o["page"]!="codex") return false;

  const char* names[]={"running","completed","waiting","failed","idle","","stopped","unknown"};
  for (int i=0;i<8;i++) if (i!=Offline && t["state"]==names[i]) f.state=State(i);
  if (f.state==Connecting || !number(t["active"],65535) ||
      !number(t["waiting"],t["active"].as<uint32_t>()) ||
      (t["waiting"]!=0)!=(f.state==Waiting) ||
      !optional(t,"elapsed_s",f.elapsed,INT32_MAX)) return false;
  f.active=t["active"];
  f.waiting=t["waiting"];
  if (t.containsKey("completed")) {
    if (!number(t["completed"],65535)) return false;
    f.completed=t["completed"];
  }
  if (!t["project"].isNull()) {
    const char* name=t["project"];
    if (!name || !*name || strlen(name)>=sizeof(f.project) ||
        strspn(name,"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")!=strlen(name) ||
        *name=='-' || *name=='_' || t["id"].isNull()) return false;
    strcpy(f.project,name);
  }
  if (!t.containsKey("id") || !t.containsKey("notice")) return false;
  if (t["id"].isNull()) {
    if (f.state!=Idle && f.state!=Unknown) return false;
  } else if (!tag(t["id"],'T',f.id,sizeof(f.id))) return false;
  if (!t["notice"].isNull() && ((f.state!=Completed && f.state!=Stopped) ||
      !tag(t["notice"],'N',f.notice,sizeof(f.notice)))) return false;
  const char* m[]={"cpu","ram","battery"}, *a[]={"wechat","mail","messages"};
  for (int i=0;i<3;i++) {
    if (!optional(o["metrics"],m[i],f.metrics[i],100) ||
        !optional(o["apps"],a[i],f.apps[i],INT32_MAX)) return false;
  }
  JsonObjectConst metrics=o["metrics"];
  if (!metrics["power"].isNull()) {
    if (f.metrics[2]<0) return false;
    if (metrics["power"]=="charging") f.power=Charging;
    else if (metrics["power"]=="ac") f.power=AC;
    else if (metrics["power"]=="battery") f.power=OnBattery;
    else return false;
  }
  if (metrics.containsKey("ram_used_mib") || metrics.containsKey("ram_total_mib")) {
    if (f.metrics[1]<0 || !number(metrics["ram_total_mib"],1u<<24)) return false;
    f.totalMiB=metrics["ram_total_mib"];
    if (!f.totalMiB || !number(metrics["ram_used_mib"],f.totalMiB)) return false;
    f.usedMiB=metrics["ram_used_mib"];
  }
  if (metrics.containsKey("cpu_history")) {
    JsonArrayConst history=metrics["cpu_history"];
    if (!history.size() || history.size()>30) return false;
    for (JsonVariantConst v : history) {
      if (!v.isNull() && !number(v,100)) return false;
      f.trend[f.samples++]=v.isNull()?-1:v.as<int>();
    }
    if (f.trend[f.samples-1]!=f.metrics[0]) return false;
  }
  return true;
}

class Receiver {
  char line[1025], sid[9]={}, retired[8][9]={}, seen[64][12]={};
  size_t len=0;
  uint32_t seq=0, retiredIndex=0, seenIndex=0, started=0;
  bool dropping=false, effect=false;

  bool accept(const Frame& next, uint32_t now) {
    bool fresh=strcmp(sid,next.sid)!=0;
    if (fresh) {
      for (auto& old : retired) if (!strcmp(old,next.sid)) return false;
      strcpy(retired[retiredIndex++%8],sid);
      strcpy(sid,next.sid);
      memset(seen,0,sizeof(seen));
    } else if (next.seq<=seq) return false;
    if (fresh || frame.state!=next.state || strcmp(frame.notice,next.notice)) effect=false;
    if (next.notice[0]) {
      bool known=false;
      for (auto& id : seen) if (!strcmp(id,next.notice)) known=true;
      if (!known) {
        strcpy(seen[seenIndex++%64],next.notice);
        if (!fresh && frame.state!=Offline) { effect=true; started=now; plays++; }
      }
    }
    frame=next; seq=next.seq; last=now;
    return true;
  }

 public:
  Frame frame;
  uint32_t last=0, plays=0;
  void tick(uint32_t now) {
    if (now-last>=10000 && frame.state!=Offline) {
      Frame empty;
      empty.state=Offline;
      empty.neon=frame.neon;
      empty.brightness=frame.brightness;
      frame=empty;
      effect=false;
    }
    if (effect && now-started>=(frame.state==Stopped ? 600u : 2700u)) effect=false;
  }
  bool lit(uint32_t now) const {
    return effect && (frame.state==Stopped || (now-started)%900<480);
  }
  bool feed(char c, uint32_t now) {
    if (c!='\n') {
      if (len<1024 || (len==1024 && c=='\r')) line[len++]=c;
      else dropping=true;
      return false;
    }
    tick(now);
    Frame candidate;
    if (len && line[len-1]=='\r') --len;
    bool ok=!dropping && parse(line,len,candidate) && accept(candidate,now);
    dropping=false; len=0;
    return ok;
  }
};
}  // namespace momo
