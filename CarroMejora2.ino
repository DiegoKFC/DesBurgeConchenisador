#include <WiFi.h>
#include <WebServer.h>

// ====== WiFi ======
const char* WIFI_SSID = "Totalplay-2.4G-d000";
const char* WIFI_PASS = "6sFwKJw58pAjsgAZ";
WebServer server(80);

// ====== Motores (puente H) ======
const int ENA = 7;
const int IN1 = 6;
const int IN2 = 5;
const int ENB = 2;
const int IN3 = 4;
const int IN4 = 3;
int VEL_BASE = 200;   // velocidad base (0-255)

// ====== Ultrasonido (HC-SR04) ======
const int TRIG_PIN = 17;
const int ECHO_PIN = 16;

// ====== PIR + BUZZER + LED ======
const int pirPin = 22;
const int buzzerPin = 20;
const int ledPin = 21;
int pirState = LOW;
int pirValue = LOW;

// ====== FOTORESISTENCIA (LDR) ======
const int ldrPin = 26;     // GP26 (ADC0)
const int buzzerLdrPin = 15; // Buzzer activo para el LDR
int valorLdr = 1000;
int umbralLuz = 965;      // Ajusta según tu iluminación

unsigned long lastBeep = 0;
const unsigned long beepInterval = 200;
const unsigned long beepDuration = 100;

// ---------------------------------------------------------------
// Funciones auxiliares HTTP
inline void sendOK() {
  server.sendHeader("Connection", "close");
  server.send(200, "text/plain", "OK");
}
inline void sendText(const String& s) {
  server.sendHeader("Connection", "close");
  server.send(200, "text/plain", s);
}

// ---------------------------------------------------------------
// Motores
void setMotors(int left, int right) {
  int wl = constrain(abs(left), 0, 255);
  int wr = constrain(abs(right), 0, 255);

  // Motor izquierdo
  if (left > 0)      { digitalWrite(IN1, HIGH); digitalWrite(IN2, LOW); }
  else if (left < 0) { digitalWrite(IN1, LOW);  digitalWrite(IN2, HIGH); }
  else               { digitalWrite(IN1, LOW);  digitalWrite(IN2, LOW); }
  analogWrite(ENA, wl);

  // Motor derecho
  if (right > 0)      { digitalWrite(IN3, HIGH); digitalWrite(IN4, LOW); }
  else if (right < 0) { digitalWrite(IN3, LOW);  digitalWrite(IN4, HIGH); }
  else                { digitalWrite(IN3, LOW);  digitalWrite(IN4, LOW); }
  analogWrite(ENB, wr);
}

void detener()          { setMotors(0, 0); }
void adelante()         { setMotors(VEL_BASE, VEL_BASE); }
void atras()            { setMotors(-VEL_BASE, -VEL_BASE); }
void girar_izquierda()  { setMotors(-VEL_BASE, VEL_BASE); }
void girar_derecha()    { setMotors(VEL_BASE, -VEL_BASE); }

// ---------------------------------------------------------------
// Ultrasonido
void initUltrasonico() {
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  digitalWrite(TRIG_PIN, LOW);
}

float leerDistanciaCM() {
  unsigned long us[5];
  for (int i = 0; i < 5; i++) {
    digitalWrite(TRIG_PIN, LOW);  delayMicroseconds(4);
    digitalWrite(TRIG_PIN, HIGH); delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);
    us[i] = pulseIn(ECHO_PIN, HIGH, 25000UL);
    delay(5);
  }
  for (int i = 0; i < 5; i++) 
    for (int j = i + 1; j < 5; j++) 
      if (us[j] < us[i]) { auto t = us[i]; us[i] = us[j]; us[j] = t; }
  unsigned long u = us[2];
  if (u == 0) return -1.0;
  return u / 58.0;
}

// ---------------------------------------------------------------
// Handlers HTTP
void handleRoot()  { sendText("OK\n"); }
void handlePing()  { sendText("pong\n"); }
void handleNotFound() { server.sendHeader("Connection", "close"); server.send(404, "text/plain", "Not found"); }

void handleAdelante()        { adelante();        sendOK(); }
void handleAtras()           { atras();           sendOK(); }
void handleGirarIzquierda()  { girar_izquierda(); sendOK(); }
void handleGirarDerecha()    { girar_derecha();   sendOK(); }
void handleDetener()         { detener();         sendOK(); }

void handleVelocidad() {
  if (server.hasArg("v")) VEL_BASE = constrain(server.arg("v").toInt(), 0, 255);
  sendText(String(VEL_BASE));
}

void handleDistancia() {
  float d = leerDistanciaCM();
  if (d < 0) {
    server.sendHeader("Connection", "close");
    server.send(503, "application/json", "{\"cm\":null}");
  } else {
    char buf[16]; dtostrf(d, 0, 1, buf);
    String json = String("{\"cm\":") + buf + "}";
    server.sendHeader("Connection", "close");
    server.send(200, "application/json", json);
  }
}

// === PIR ===
void handlePir() {
  pirValue = digitalRead(pirPin);
  server.sendHeader("Connection", "close");
  server.send(200, "text/plain", pirValue == HIGH ? "1" : "0");
}

// === LDR ===
void handleLdr() {
  valorLdr = analogRead(ldrPin);
  server.sendHeader("Connection", "close");
  server.send(200, "text/plain", String(valorLdr));
}

// ---------------------------------------------------------------
// SETUP
void setup() {
  Serial.begin(115200);
  delay(500);

  // Motores
  pinMode(IN1, OUTPUT); pinMode(IN2, OUTPUT); pinMode(ENA, OUTPUT);
  pinMode(IN3, OUTPUT); pinMode(IN4, OUTPUT); pinMode(ENB, OUTPUT);
  detener();

  // Ultrasonido
  initUltrasonico();

  // PIR + LED + BUZZER
  pinMode(pirPin, INPUT);
  pinMode(buzzerPin, OUTPUT);
  pinMode(ledPin, OUTPUT);
  digitalWrite(buzzerPin, LOW);
  digitalWrite(ledPin, LOW);

  // LDR
  pinMode(ldrPin, INPUT);
  pinMode(buzzerLdrPin, OUTPUT);
  digitalWrite(buzzerLdrPin, LOW);

  // WiFi
  WiFi.mode(WIFI_STA);
  #ifdef ARDUINO_ARCH_RP2040
    WiFi.setHostname("pico-car");
  #endif
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Conectando a WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }
  Serial.println();
  Serial.print("WiFi OK. IP: "); Serial.println(WiFi.localIP());

  // Endpoints
  server.on("/", handleRoot);
  server.on("/ping", handlePing);
  server.on("/adelante", handleAdelante);
  server.on("/atras", handleAtras);
  server.on("/girar_izquierda", handleGirarIzquierda);
  server.on("/girar_derecha", handleGirarDerecha);
  server.on("/detener", handleDetener);
  server.on("/velocidad", handleVelocidad);
  server.on("/distancia", handleDistancia);
  server.on("/pir", handlePir);
  server.on("/ldr", handleLdr);  // <---- NUEVO endpoint LDR
  server.onNotFound(handleNotFound);
  server.begin();

  Serial.println("HTTP server listo.");
  Serial.println("Listo para sensores PIR y LDR...");
}

// ---------------------------------------------------------------
// LOOP
void loop() {
  server.handleClient();

  // ====== PIR ======
  int val = digitalRead(pirPin);
  unsigned long now = millis();

  if (val == HIGH) {
    if (pirState == LOW) {
      Serial.println("Movimiento detectado!");
      pirState = HIGH;
      lastBeep = now;
    }
    if (now - lastBeep >= beepInterval) {
      tone(buzzerPin, 2000);
      analogWrite(ledPin, 255);
      delay(beepDuration);
      noTone(buzzerPin);
      analogWrite(ledPin, 0);
      lastBeep = now;
    }
  } else {
    if (pirState == HIGH) {
      Serial.println("Movimiento terminó");
      pirState = LOW;
      noTone(buzzerPin);
      analogWrite(ledPin, 0);
    }
  }

  // ====== LDR ======
  valorLdr = analogRead(ldrPin);
  if (valorLdr < umbralLuz) {
    digitalWrite(buzzerLdrPin, HIGH);
  } else {
    digitalWrite(buzzerLdrPin, LOW);
  }

  delay(100);
}
