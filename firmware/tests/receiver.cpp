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
