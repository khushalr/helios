// Independent reproduction of acquisition protocol used in the experiment.
// Blue photovoltaic LED -> A0; red -> A1; cathodes -> GND.
// No external bias. Nominal ADC reference 5 V.
const unsigned long PERIOD = 10000;
unsigned long deadline = PERIOD, sequence = 0, count = 0;
float blueTotal = 0, redTotal = 0;
void setup() {
  Serial.begin(9600);
  delay(100);
  Serial.println("Measurement,Elapsed_seconds,Blue_V,Red_V,Samples");
}
void loop() {
  unsigned long now = millis();
  blueTotal += analogRead(A0) * 5.0f / 1023.0f;
  redTotal += analogRead(A1) * 5.0f / 1023.0f;
  ++count;
  if ((long)(now - deadline) > 0) {
    Serial.print(++sequence); Serial.print(',');
    Serial.print(now / 1000.0f, 3); Serial.print(',');
    Serial.print(blueTotal / count, 3); Serial.print(',');
    Serial.print(redTotal / count, 3); Serial.print(',');
    Serial.println(count);
    deadline += PERIOD;
    blueTotal = redTotal = 0; count = 0;
  }
  delay(10);
}
