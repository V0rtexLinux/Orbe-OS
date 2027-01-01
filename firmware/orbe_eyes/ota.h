#pragma once
// Baseado em voice_buddy/ota.h do deskbot (Apache-2.0).
// Alterado para o Orbe: mDNS orbe.local; atualização exige OTA_PASSWORD_S.
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <Update.h>
#include "bridge_link.h"

namespace ota {
static volatile bool inProgress = false;
static bool uploadOk = false;
static String uploadErr;
static WebServer server(8080);

static bool enabled() { return strlen(OTA_PASSWORD_S) >= 12; }
static bool authorized() { return enabled() && server.authenticate("orbe", OTA_PASSWORD_S); }

static void handleInfo() {
  String j = "{\"device\":\"" OTA_HOSTNAME "\",\"hostname\":\"" OTA_HOSTNAME ".local\","
             "\"ota\":" + String(enabled() ? "true" : "false") + "}";
  server.send(200, "application/json", j);
}
static void handleUpdateDone() {
  if (!enabled()) { server.send(403, "text/plain", "OTA disabled\n"); return; }
  if (!authorized()) { server.requestAuthentication(); return; }
  if (uploadOk && !Update.hasError()) {
    server.send(200, "text/plain", "OK, rebooting\n");
    delay(400);
    ESP.restart();
  } else {
    String msg = "OTA failed: " + (uploadErr.length() ? uploadErr : String("update failed")) + "\n";
    inProgress = false;
    linknet::otaBusy = false;
    server.send(500, "text/plain", msg);
  }
}
static void handleUpdateUpload() {
  HTTPUpload &up = server.upload();
  if (up.status == UPLOAD_FILE_START) {
    uploadOk = false;
    uploadErr = "";
    if (!authorized()) { uploadErr = "unauthorized"; return; }
    if (linknet::emergency.load()) { uploadErr = "emergency active"; return; }
    inProgress = true;
    linknet::otaBusy = true;
    audio::uplinkEnabled = false;
    audio::flushPlay = true;
    servo::stop();
    if (!Update.begin(UPDATE_SIZE_UNKNOWN, U_FLASH)) uploadErr = Update.errorString();
  } else if (up.status == UPLOAD_FILE_WRITE) {
    if (inProgress && linknet::emergency.load() && !uploadErr.length()) {
      Update.abort(); uploadErr = "emergency active";
    }
    if (inProgress && !uploadErr.length()) {
      if (Update.write(up.buf, up.currentSize) != up.currentSize) uploadErr = Update.errorString();
    }
  } else if (up.status == UPLOAD_FILE_END) {
    if (inProgress && !uploadErr.length()) {
      if (Update.end(true)) uploadOk = true;
      else uploadErr = Update.errorString();
    }
  } else if (up.status == UPLOAD_FILE_ABORTED) {
    if (inProgress) {
      Update.abort();
      servo::setBlocked(false);
      servo::setBlocked(linknet::emergency.load());
    }
    uploadOk = false;
    uploadErr = "aborted";
    inProgress = false;
    linknet::otaBusy = false;
  }
}

static void task(void *) {
  while (WiFi.status() != WL_CONNECTED) delay(250);
  if (MDNS.begin(OTA_HOSTNAME)) MDNS.addService("http", "tcp", 8080);
  server.on("/info", HTTP_GET, handleInfo);
  server.on("/update", HTTP_POST, handleUpdateDone, handleUpdateUpload);
  server.begin();
  for (;;) {
    server.handleClient();
    delay(inProgress ? 1 : 10);
  }
}
static void begin() {
  if (linknet::started.load()) xTaskCreatePinnedToCore(task, "ota", 8192, nullptr, 1, nullptr, 1);
}
}
