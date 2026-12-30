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
  f.page=Codex; f.active=3; f.waiting=1; f.state=Waiting; f.demo=false;
  strcpy(f.project,"MyLifeOS");
  char text[48];
  d.subtitle(f,0,text);
  assert(!strcmp(text,"T2  MyLifeOS"));
  for (int pet=0;pet<2;pet++) {
    f.neon=pet;
    d.draw(f,500,0);
    assert(d.pixels[20*240+80]==rgb(colors[Running]));
    assert(d.pixels[20*240+131]==rgb(colors[Waiting]));
    fwrite(d.pixels,2,240*240,stdout);
  }
  f.state=Running; f.waiting=0;
  strcpy(f.id,"T1"); strcpy(f.project,"ESP32");
  d.draw(f,500,0);
  fwrite(d.pixels,2,240*240,stdout);
  strcpy(f.id,"T999999"); strcpy(f.project,"WWWWWWWWWWWW");
  f.active=65535;
  d.subtitle(f,0,text);
  assert(d.measure(text,14)<=216 && strstr(text,"00:01:03"));
  d.draw(f,500,0);
  assert(!d.missing);
  fwrite(d.pixels,2,240*240,stdout);
  assert(130+15+d.measure("99+",14)<227-d.measure("23:59",17));
  for(int pet=0;pet<2;pet++) {
    f.neon=pet;
    strcpy(f.id,"T2"); strcpy(f.project,"MyLifeOS");
    for(int stage=0;stage<4;stage++) {
      f.state=stage==0?Running:stage==2?Completed:Waiting;
      f.demo=stage==3;
      f.active=stage==2?0:stage==3?65535:3;
      f.waiting=stage==1?1:stage==3?30000:0;
      f.completed=stage==2?5:stage==3?65535:2;
      d.subtitle(f,0,text);
      if(f.state==Waiting) assert(!strcmp(text,"T2  MyLifeOS"));
      if(f.state==Completed) assert(!strcmp(text,"已完成 5 项"));
      d.draw(f,500,0);
      int x=f.demo?40:12, step=f.demo?45:55;
      assert(d.pixels[19*240+x]==rgb(colors[Running]));
      assert(d.pixels[13*240+x+step+4]==rgb(colors[Waiting]));
      assert(d.pixels[21*240+x+2*step+4]==rgb(0x52dcff));
      assert(!d.missing);
      fwrite(d.pixels,2,240*240,stdout);
    }
  }
  f=Frame{};
  f.page=Performance;
  strcpy(f.clock,"16:30");
  int8_t trend[]={6,14,16,18,57,72,55,65,24,11,8,0,9,21,23,40,87,92,100,78,66,45,12,8,9,7,5,12,43,38};
  for (int pet=0;pet<2;pet++) {
    f.neon=pet;
    for (int stage=0;stage<3;stage++) {
      f.state=stage==0?Running:stage==1?Idle:Unknown;
      f.samples=stage==2?0:30;
      memcpy(f.trend,trend,sizeof(trend));
      f.metrics[0]=stage==2?-1:38;
      f.metrics[1]=stage==2?-1:82;
      f.metrics[2]=stage==2?-1:stage==0?72:100;
      f.usedMiB=stage==2?0:13435;
      f.totalMiB=stage==2?0:16384;
      f.power=stage==0?Charging:stage==1?AC:Unspecified;
      d.draw(f,500,0);
      assert(!d.missing);
      if (!stage) assert(d.pixels[64*240+155]==rgb(0x69e6b3));
      fwrite(d.pixels,2,240*240,stdout);
    }
  }
  f.power=OnBattery;
  d.draw(f,0,0);
  f.page=Unread;
  d.draw(f,0,0);
  assert(!d.missing);
}
