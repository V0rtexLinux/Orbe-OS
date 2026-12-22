#include <ArduinoJson.h>
#include <Arduino_GFX_Library.h>
#include "pin_config.h"
#include <Wire.h>

Arduino_DataBus *bus = new Arduino_ESP32QSPI(
  LCD_CS, LCD_SCLK, LCD_SDIO0, LCD_SDIO1, LCD_SDIO2, LCD_SDIO3
);
Arduino_CO5300 *gfx = new Arduino_CO5300(
  bus, LCD_RESET, 0, LCD_WIDTH, LCD_HEIGHT, 6, 0, 0, 0
);

void errorReply(const char *s){ StaticJsonDocument<96> d; d["error"]=s; serializeJson(d,Serial); Serial.println(); }
void setup(){
  Serial.begin(115200);
  Wire.begin(IIC_SDA, IIC_SCL);
  if(!gfx->begin()) { errorReply("display_init_failed"); return; }
  gfx->fillScreen(RGB565_BLACK);
  gfx->setBrightness(128);
}
void loop(){
  if(!Serial.available()) return; String line=Serial.readStringUntil('\n'); StaticJsonDocument<2048> in;
  if(deserializeJson(in,line)){errorReply("invalid_json");return;} const char *name=in["screen"]|"";
  if(!name[0]){errorReply("missing_screen");return;}
  if(strcmp(name,"home")&&strcmp(name,"status")&&strcmp(name,"text")&&strcmp(name,"clear")){errorReply("unknown_screen");return;}
  if(!gfx) { errorReply("display_not_initialized"); return; }
  gfx->fillScreen(RGB565_BLACK);
  if(!strcmp(name,"text")) {
    const char *text = in["data"]["text"] | "";
    gfx->setCursor(24, 220); gfx->setTextColor(RGB565_WHITE); gfx->setTextSize(2); gfx->print(text);
  }
  StaticJsonDocument<128> out; out["ok"]=true; out["screen"]=name; serializeJson(out,Serial); Serial.println();
}
