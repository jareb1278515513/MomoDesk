#include "../MomoDesk/receiver.h"
#include <cassert>
#include <fstream>
#include <string>
using namespace momo;
std::string sub(std::string s, const std::string& a,const std::string& b) {
  return s.replace(s.find(a),a.size(),b);
}
int main() {
  std::ifstream in("protocol/snapshots.jsonl");
  std::string a,b;
  assert(getline(in,a) && getline(in,b));
  Receiver r;
  auto send=[&](std::string s,uint32_t now) {
    int accepted=0;
    for (char c:s+"\n") accepted+=r.feed(c,now);
    return accepted;
  };
  auto c=sub(b,"18,","19,");
  assert(send("bad\n"+a+"\r",0)==1 && r.frame.state==Waiting);
  assert(r.frame.active==2 && r.frame.waiting==1 && !*r.frame.project);
  assert(r.frame.completed==-1);
  Receiver lamps;
  auto setLight=[&](std::string value) {
    auto line=sub(a,"{","{\"light\":"+value+",");
    bool ok=false;
    for (char ch:line+"\n") ok=lamps.feed(ch,10);
    return ok;
  };
  for (auto bad : {"1","0","null","[]","\"false\""}) assert(!setLight(bad));
  assert(setLight("false") && !lamps.frame.light && lamps.frame.state==Waiting);
  for (char ch:b+"\n") lamps.feed(ch,20);
  assert(lamps.frame.light && lamps.plays==1);
  Receiver monitor;
  auto performance=[&](std::string extra) {
    auto line=sub(a,"\"cpu\":32",extra+",\"cpu\":32");
    bool ok=false;
    for (char ch:line+"\n") ok=monitor.feed(ch,10);
    return ok;
  };
  for (auto bad : {R"("power":"other")",R"("ram_total_mib":0,"ram_used_mib":0)",
                   R"("ram_used_mib":123)",R"("ram_used_mib":5,"ram_total_mib":4)",
                   R"("cpu_history":[101,32])",R"("cpu_history":[])",R"("cpu_history":[99])",
                   R"("cpu_history":[true,32])",R"("cpu_history":{})"})
    assert(!performance(bad));
  assert(!performance("\"cpu_history\":["
      "0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,32]"));
  assert(performance(R"("power":"ac","ram_used_mib":11141,"ram_total_mib":16384,"cpu_history":[null,0,100,32])"));
  assert(monitor.frame.power==AC && monitor.frame.samples==4 && monitor.frame.trend[0]==-1 &&
         monitor.frame.usedMiB==11141 && monitor.frame.totalMiB==16384);
  for (char ch:b+"\n") monitor.feed(ch,20);
  assert(!monitor.frame.samples && !monitor.frame.totalMiB && monitor.frame.power==Unspecified);
  Receiver batches;
  auto withCount=[&](std::string count) {
    auto line=sub(a,"\"active\":2","\"completed\":"+count+",\"active\":2");
    bool ok=false;
    for(char ch:line+"\n") ok=batches.feed(ch,10);
    return ok;
  };
  for (auto bad : {"true","null","-1","65536","2.5","\"2\"","[]"})
    assert(!withCount(bad));
  assert(withCount("65535") && batches.frame.completed==65535);
  assert(batches.frame.state==Waiting && batches.frame.waiting==1 && !batches.plays);
  for (char ch:b+"\n") batches.feed(ch,20);
  assert(batches.frame.completed==-1 && batches.plays==1);
  Receiver projects;
  auto withName=[&](std::string name) {
    auto line=sub(a,"\"active\":2","\"project\":"+name+",\"active\":3");
    bool ok=false;
    for(char ch:line+"\n") ok=projects.feed(ch,10);
    return ok;
  };
  for (auto bad : {"true","1","[]","\"\"","\"/tmp/home\"","\"_bad\"",
                   "\"private file\"","\"1234567890123\"","\"中文\""})
    assert(!withName(bad));
  assert(withName("\"MyLifeOS\""));
  assert(projects.frame.active==3 && projects.frame.waiting==1 &&
         !strcmp(projects.frame.project,"MyLifeOS"));
  for(char ch:b+"\n") projects.feed(ch,20);
  assert(!*projects.frame.project && projects.frame.waiting==0);
  for (auto bad : {sub(b,"70,","9,"),sub(b,"70,","101,"),sub(b,"70,","70.0,"),
                   sub(b,"70,","true,"),sub(b,"70,","\"70\","),sub(b,"70,","-1,"),
                   sub(b,"\"v\":1","\"v\":2"),sub(b,"{","{\"v\":1,"),
                   sub(b,"{","{\"extra\":\"\xff\","),sub(b,"mail","missing"),
                   sub(b,"16:21","24:21"),sub(b,"completed","offline"),b+"{}",
                   b+std::string(1025-b.size(),' '),std::string(5000,'x'),a})
    assert(!send(bad,9999) && r.last==0 && r.frame.state==Waiting);
  assert(send(b+"\n"+c,9999)==2 && r.plays==1);
  assert(r.lit(9999) && !r.lit(10479) && r.lit(10899));
  r.tick(12699); assert(!r.lit(12699));
  r.tick(19998); assert(r.frame.state==Completed);
  r.tick(19999); assert(r.frame.state==Offline && r.frame.metrics[0]==-1);
  assert(!send(c,20000));
  assert(send(sub(sub(c,"19,","20,"),"N9","N10"),20001) && r.plays==1);
  assert(send(sub(a,"b64a9d70","deadbeef"),20002) && !send(b,20003));
  Receiver wrap;
  for (char ch:a+"\n") wrap.feed(ch,UINT32_MAX-999);
  wrap.tick(8999); assert(wrap.frame.state==Waiting);
  wrap.tick(9000); assert(wrap.frame.state==Offline);
  Receiver full;
  std::string utf8=sub(b,"{","{\"x\":\"橘猫\",");
  for (char ch:utf8+std::string(1024-utf8.size(),' ')+"\r\n") full.feed(ch,100);
  assert(full.frame.neon && full.plays==0 && full.frame.brightness==70);
}
