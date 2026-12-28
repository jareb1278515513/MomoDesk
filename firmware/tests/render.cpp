#include "../MomoDesk/display.h"
#include <cassert>
#include <cstdio>
using namespace momo;
int main() {
  static Display d;
  Frame f;
  f.demo=true;
  f.elapsed=63;
  strcpy(f.clock,"16:30");
  strcpy(f.id,"T2");
  d.pattern();
  for(int pet=0;pet<2;pet++) {
    f.neon=pet;
    for(int s=0;s<11;s++) {
      f.page=s<9?Codex:s==9?Performance:Unread;
      f.state=s<9?State(s):Running;
      f.metrics[0]=86; f.apps[0]=100; f.apps[2]=0;
      for(int frame=0;frame<60;frame++) {
        d.draw(f,frame*84,100);
        assert(!d.missing);
        if (frame==2) fwrite(d.pixels,2,240*240,stdout);
      }
    }
  }
}
