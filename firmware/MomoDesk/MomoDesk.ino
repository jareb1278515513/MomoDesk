// Waveshare ESP32-S3-LCD-1.3-B NoPrism，Arduino-ESP32 2.0.12。
#include <Arduino.h>
#include <TFT_eSPI.h>
#include <Adafruit_NeoPixel.h>
#include "display.h"

using namespace momo;
constexpr int BL=20, LED=15, CHANNEL=1;
constexpr uint32_t PERIOD=80, TEST_MS=4500;
TFT_eSPI lcd;
Adafruit_NeoPixel light(1,LED,NEO_GRB+NEO_KHZ800);
Receiver receiver;
Display* screen;
uint32_t boot, refresh, report, frames, epoch, lastColor=0;
int level=-1;
bool testing=true, dirty=true;
State previous=Connecting;

void brightness(int percent) {
  if (level==percent) return;
  ledcWrite(CHANNEL, (255*percent+50)/100);
  level=percent;
}

void lamp(uint32_t color,int power) {
  uint32_t value=light.Color(((color>>16)&255)*power/255,
                             ((color>>8)&255)*power/255,(color&255)*power/255);
  if (value==lastColor) return;
  light.setPixelColor(0,value);
  light.show();
  lastColor=value;
}

void present() {
  lcd.startWrite();
  for(int y=0;y<240;y+=16)
    lcd.pushImage(0,y,240,16,screen->pixels+y*240);
  lcd.endWrite();
  frames++;
}

void setup() {
  Serial.setRxBufferSize(4096);
  Serial.begin(115200,SERIAL_8N1,44,43);
  light.begin();
  light.clear();
  light.show();
  ledcSetup(CHANNEL,5000,8);
  ledcAttachPin(BL,CHANNEL);
  brightness(10);
  lcd.init();
  lcd.invertDisplay(true);
  lcd.setRotation(2);
  lcd.setSwapBytes(true);
  screen=static_cast<Display*>(ps_malloc(sizeof(Display)));
  if (!screen) screen=static_cast<Display*>(malloc(sizeof(Display)));
  if (!screen) {
    lcd.fillScreen(TFT_RED);
    Serial.println("MOMO error=buffer");
    return;
  }
  new (screen) Display();
  screen->pattern();
  present();
  boot=epoch=report=receiver.last=millis();
}

void loop() {
  if (!screen) { yield(); return; }
  uint32_t now=millis();
  for(int n=0;n<1024 && Serial.available();n++) {
    if (receiver.feed(Serial.read(),now)) { dirty=true; testing=false; }
  }
  if (testing && now-boot<TEST_MS) {
    int stage=(now-boot)/1500;
    brightness(stage==0?10:stage==1?50:100);
    lamp(0xff0000>>(stage*8),20);
    yield();
    return;
  }
  testing=false;
  receiver.tick(now);
  const Frame& f=receiver.frame;
  if (previous!=f.state) { epoch=now; previous=f.state; dirty=true; }
  brightness(f.brightness);
  int power=0;
  switch(f.state) {
    case Running: power=22; break;
    case Failed: power=18; break;
    case Waiting: power=5+abs(int((now-epoch)%2000)-1000)/40; break;
    case Idle: power=6; break;
    case Completed: case Stopped: power=receiver.lit(now)?28:0; break;
    default: break;
  }
  lamp(colors[f.state],f.light?power:0);
  if (dirty || (now-refresh>=PERIOD && f.state!=Connecting && f.state!=Stopped &&
                f.state!=Unknown)) {
    refresh=now;
    screen->draw(f,now-epoch,now-receiver.last);
    present();
    dirty=false;
  }
  // 独立上行诊断，主机下行仍只接收 v1 JSON。只报告计数，不回显原文。
  if (now-report>=2000) {
    Serial.printf("MOMO seq=%u state=%d pet=%d page=%d bl=%d plays=%u fps10=%u psram=%u missing=%d\n",
      unsigned(f.seq),int(f.state),int(f.neon),int(f.page),level,unsigned(receiver.plays),
      unsigned(frames*10000/(now-report)),unsigned(ESP.getPsramSize()),int(screen->missing));
    Serial.printf("MOMO tasks seq=%u running=%u waiting=%u aliasLen=%u",
      unsigned(f.seq),unsigned(f.active-f.waiting),unsigned(f.waiting),unsigned(strlen(f.project)));
    if (f.completed>=0) Serial.printf(" completed=%u",unsigned(f.completed));
    Serial.print("\n");
    if (f.page==Performance && !f.demo)
      Serial.printf("MOMO perf seq=%u cpu=%d ram=%d battery=%d power=%d used=%u total=%u samples=%u\n",
        unsigned(f.seq),int(f.metrics[0]),int(f.metrics[1]),int(f.metrics[2]),int(f.power),
        unsigned(f.usedMiB),unsigned(f.totalMiB),unsigned(f.samples));
    if (f.seq)
      Serial.printf("MOMO light seq=%u enabled=%d on=%d\n",
        unsigned(f.seq),int(f.light),int(lastColor!=0));
    report=now;
    frames=0;
  }
  yield();
}
