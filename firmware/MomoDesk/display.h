#pragma once
#include "receiver.h"
#include "sprites.h"
#include "glyphs.h"
#include <stdio.h>

namespace momo {
inline uint16_t rgb(uint32_t c) {
  return ((c>>8)&0xf800)|((c>>5)&0x7e0)|((c>>3)&31);
}
static const uint32_t colors[]={0x54f6a2,0x54f6a2,0xffcf52,0xff686d,0x8cb6ff,
                                0xb5b8cd,0xffa45a,0xb5b8cd,0xb5b8cd};
static const char* titles[]={"正在工作","本轮完成","等待确认","意外中断","休息一下",
                              "连接中断","已停止","状态未知","等待连接"};

struct Display {
  uint16_t pixels[240*240];
  bool missing=false;

  void rect(int x,int y,int w,int h,uint16_t color) {
    for (int j=y;j<y+h && j<240;j++)
      for (int i=x;i<x+w && i<240;i++)
        if (i>=0 && j>=0) pixels[j*240+i]=color;
  }
  uint16_t blend(uint16_t a,uint16_t b,int weight) {
    int k=15-weight;
    return (((a>>11)*k+(b>>11)*weight)/15<<11) |
           ((((a>>5)&63)*k+((b>>5)&63)*weight)/15<<5) |
           (((a&31)*k+(b&31)*weight)/15);
  }
  // 固定文案以及经过字段验证的 ASCII，无外部任意文本。
  const Glyph* next(const char*& p,int size) {
    uint16_t code=uint8_t(*p++);
    if (code>=224) {
      code=(code&15)<<12;
      code|=(*p++&63)<<6;
      code|=*p++&63;
    }
    for (auto& g:glyphs) if (g.code==code && g.size==size) return &g;
    missing=true;
    return nullptr;
  }
  int measure(const char* text,int size) {
    int width=0;
    const char* p=text;
    while (*p) {
      const Glyph* g=next(p,size);
      if (g) width+=g->width;
    }
    return width;
  }
  void label(const char* text,int x,int cy,int size,uint16_t color,int align=0) {
    x-=measure(text,size)*align/2;
    int y=cy-(size+4)/2;
    for (const char* p=text;*p;) {
      const Glyph* g=next(p,size);
      if (!g) continue;
      int n=0;
      for (int j=0;j<size+4;j++) for(int i=0;i<g->width;i++,n++) {
        int alpha=(coverage[g->offset+n/2]>>(n%2?0:4))&15;
        if (alpha && x+i>=0 && x+i<240 && y+j>=0 && y+j<240) {
          auto& pixel=pixels[(y+j)*240+x+i];
          pixel=blend(pixel,color,alpha);
        }
      }
      x+=g->width;
    }
  }
  void pet(const Frame& f,uint32_t ms,bool small=false) {
    int state=f.state==Connecting?Unknown:f.state;
    int frame=firstFrame[(f.neon?8:0)+state]+(state<6?(ms%5000)*12/1000:0);
    int pos=0;
    for (uint32_t i=offsets[frame];i<offsets[frame+1];i+=2) {
      int end=pos+runs[i], color=runs[i+1];
      if (!color) { pos=end; continue; }
      for (;pos<end;pos++) {
        int x=pos%80,y=pos/80;
        if (!small) rect(x*3,y*3,3,3,palette[color]);
        else if (x>=10 && x<70 && y>=15 && y<55)
          rect(11+(x-10)*3/4,202+(y-15)*3/4,1,1,palette[color]);
      }
    }
  }
  void count(int x,uint32_t value,uint16_t color,int icon=-1) {
    char text[5];
    if (value>99) strcpy(text,"99+");
    else snprintf(text,sizeof(text),"%u",unsigned(value));
    if (icon<0) {
      rect(x,18,8,4,color);
      rect(x+2,16,4,8,color);
      rect(x+1,17,6,6,color);
    } else {
      // 6 × 7 像素图标，三角、问号、对勾也能在不辨颜色时区分。
      static const uint8_t shapes[][7]={
        {32,48,60,63,60,48,32},
        {30,51,3,6,12,0,12},
        {0,1,3,38,60,24,0}
      };
      for (int y=0;y<7;y++) for (int i=0;i<6;i++)
        if (shapes[icon][y] & (32>>i)) rect(x+2*i,13+2*y,2,2,color);
    }
    label(text,x+(icon<0?12:15),20,14,color);
  }
  void subtitle(const Frame& f,uint32_t age,char (&line)[48]) {
    if (f.state==Idle) strcpy(line,"暂无进行中的任务");
    else if (f.state==Offline || f.state==Connecting) strcpy(line,"正在等待 Mac");
    else if (f.state==Completed && f.completed>0)
      snprintf(line,sizeof(line),"已完成 %u 项",unsigned(f.completed));
    else if (!*f.id) strcpy(line,"—");
    else {
      char suffix[32]={};
      if (f.state==Waiting || f.state==Failed) {
        if (!*f.project) strcpy(suffix,f.state==Waiting?"  请在 Mac 上处理":"  请检查任务");
      } else if (f.state!=Unknown && f.elapsed>=0) {
        uint32_t s=f.elapsed+(f.state==Running?age/1000:0);
        if (s>=360000) strcpy(suffix,"  99h+");
        else snprintf(suffix,sizeof(suffix),"  %02u:%02u:%02u",
                      unsigned(s/3600),unsigned(s/60%60),unsigned(s%60));
      }
      char name[sizeof(f.project)];
      strcpy(name,f.project);
      for (;;) {
        snprintf(line,sizeof(line),"%s%s%s%s",f.id,*name?"  ":"",name,suffix);
        if (measure(line,14)<=216 || !*name) break;
        name[strlen(name)-1]=0;
      }
    }
  }
  void draw(const Frame& f,uint32_t ms,uint32_t age) {
    auto edge=rgb(f.neon?0x060611:0x10101f), mid=rgb(f.neon?0x0c101b:0x1d2038);
    auto accent=rgb(colors[f.state]), white=rgb(0xf7f5ff), muted=rgb(0xd1d4ed);
    for (int y=0;y<240;y++) rect(0,y,240,1,blend(edge,mid,y<134?y*15/134:(240-y)*15/106));
    const char* pages[]={"Codex","Mac 性能",f.demo?"未读提醒":"应用角标"};
    if (f.page==Codex && f.completed>=0 && (f.active>0 || f.completed>0)) {
      if (f.demo) label("演示",6,20,14,white);
      int x=f.demo?40:12, step=f.demo?45:55;
      count(x,f.active-f.waiting,rgb(colors[Running]),0);
      count(x+step,f.waiting,rgb(colors[Waiting]),1);
      count(x+2*step,f.completed,rgb(0x52dcff),2);
    } else if (f.page==Codex && f.active>0) {
      label(f.demo?"演示":"Codex",12,20,17,white);
      count(77,f.active-f.waiting,rgb(colors[Running]));
      count(128,f.waiting,rgb(colors[Waiting]));
    } else {
      rect(12,16,7,8,accent);
      label(pages[f.page],25,20,17,white);
      if (f.demo) label("演示",135,20,14,accent,1);
    }
    label(f.clock,227,20,17,muted,2);
    char line[48];
    if (f.page==Codex) {
      pet(f,ms);
      label(titles[f.state],120,190,23,accent,1);
      subtitle(f,age,line);
      label(line,120,219,14,muted,1);
    } else {
      const char* metrics[]={"CPU","内存","电量"}, *apps[]={"微信","邮件","信息"};
      const uint32_t bars[]={0x69e6b3,0xafa2ff,0x7cc6ff};
      bool perf=f.page==Performance;
      for (int i=0;i<3;i++) {
        int y=55+50*i;
        int v=perf?f.metrics[i]:f.apps[i];
        auto color=rgb(bars[i]);
        label(perf?metrics[i]:apps[i],15,y,17,white);
        if (perf && i==0) {
          // 每列两秒，新样本靠右。缺测留空，实际 0% 仍画一个像素。
          for (int j=0;j<f.samples;j++) {
            int sample=f.trend[j];
            if (sample<0) continue;
            int height=1+sample*21/100;
            rect(68+3*(30-f.samples+j),y+10-height,2,height,
                 j+1==f.samples?color:blend(mid,color,10));
          }
        } else if (perf && i==1 && f.totalMiB) {
          snprintf(line,sizeof(line),"%.1f/%g GiB",f.usedMiB/1024.,f.totalMiB/1024.);
          if (measure(line,14)<=108) label(line,111,y,14,muted,1);
        } else if (perf && i==2 && f.power!=Unspecified) {
          const char* power[]={"","充电中","已接电","电池供电"};
          label(power[f.power],111,y,14,muted,1);
        }
        if (v<0) strcpy(line,"—");
        else if (!perf && v>99) strcpy(line,"99+");
        else snprintf(line,sizeof(line),"%d%s",v,perf?"%":"");
        label(line,225,y,17,color,2);
        rect(15,y+15,210,perf?8:1,rgb(0x353750));
        if (perf && v>=0) rect(15,y+15,v*210/100,8,color);
      }
      rect(12,194,216,1,rgb(0x353750));
      pet(f,ms,true);
      label(titles[f.state],65,217,14,accent);
    }
  }
  void pattern() {
    rect(0,0,240,240,0);
    rect(2,2,236,236,0xffff);
    rect(4,4,232,232,0);
    label("屏幕测试",120,46,23,0xffff,1);
    const char* labels[]={"红","绿","蓝"};
    for (int i=0;i<3;i++) {
      rect(16+72*i,82,64,64,rgb(0xff0000>>(i*8)));
      label(labels[i],48+72*i,169,17,0xffff,1);
    }
    label("Codex",120,208,17,0xffff,1);
  }
};
} // namespace momo
