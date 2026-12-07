# ESP-01 IR Blaster + Sıcaklık/Nem Kartı

ESP-01 (ESP8266) modülünün doğrudan pin soketiyle takıldığı, IR verici, IR alıcı ve I²C sıcaklık/nem sensörü içeren 50 × 32 mm, 2 katmanlı kart.

- `index.html` — yerleşim çizimi, şema, malzeme listesi ve tasarım notları (tarayıcıda açın)
- `ir-blaster.yaml` — ESPHome yapılandırması

## Pin atamaları

| ESP-01 | Sinyal | Bağlantı |
|---|---|---|
| GPIO0 | SDA | Sensör, 4.7k pull-up |
| GPIO2 | SCL | Sensör, 4.7k pull-up |
| GPIO3 (RX) | IR_TX | 100 Ω → AO3400A kapısı, 10k pull-down |
| GPIO1 (TX) | IR_RX | TSOP38238 çıkışı, 1k seri |
| CH_PD / RST | — | 10k pull-up, RST'de reset butonu |
| VCC | 3V3 | AMS1117-3.3, 100 µF + 100 nF |

GPIO0/GPIO2 açılışta HIGH olmak zorunda; I²C pull-up'ları bunu sağlar. UART pinleri IR için kullanıldığından ilk yükleme ESP-01 karttan çıkarılıp USB adaptörle yapılır, sonrası OTA.

## Blokler

- **Güç:** USB-C (CC1/CC2 5.1k → GND) → 5V → C1 100 µF, C2 10 µF → AMS1117-3.3 → C3 22 µF, C4 100 µF → 3V3
- **IR verici:** 5V → 22 Ω → 2 seri IR LED → AO3400A drain (×2 dizi, her biri ~100 mA)
- **IR alıcı:** 3V3 → 100 Ω → TSOP VS, 4.7 µF → GND; OUT → 1k → GPIO1
- **Sensör:** J3 1×4 soket (AHT20 / SHT30 modülü), yarıkla ısıl olarak ayrılmış köşede

## Malzeme listesi

| Ref | Değer | Kılıf | Adet |
|---|---|---|---|
| J1 | USB-C 6 pin güç soketi | SMD/THT | 1 |
| R1, R2 | 5.1 kΩ | 0805 | 2 |
| C1 | 100 µF / 10 V | Elektrolitik | 1 |
| C2 | 10 µF | 0805 | 1 |
| U1 | AMS1117-3.3 | SOT-223 | 1 |
| C3 | 22 µF | 0805 / tantal | 1 |
| C4 | 100 µF / 6.3 V | Elektrolitik | 1 |
| C5 | 100 nF | 0805 | 1 |
| J2 | 2×4 dişi header | 2.54 mm | 1 |
| R3, R4 | 10 kΩ | 0805 | 2 |
| SW1 | Tact switch 6×6 | THT | 1 |
| R5, R6 | 4.7 kΩ | 0805 | 2 |
| J3 | 1×4 dişi header | 2.54 mm | 1 |
| Q1 | AO3400A | SOT-23 | 1 |
| R7 | 100 Ω | 0805 | 1 |
| R8 | 10 kΩ | 0805 | 1 |
| R9a, R9b | 22 Ω | 1206 | 2 |
| D1–D4 | IR LED 940 nm 5 mm (TSAL6200 / IR333) | THT | 4 |
| U2 | TSOP38238 / VS1838B | THT | 1 |
| R10 | 100 Ω | 0805 | 1 |
| C6 | 4.7 µF | 0805 | 1 |
| R11 | 1 kΩ | 0805 | 1 |

## Yerleşim notları

- ESP-01 anteni kartın kenarından dışarı taşmalı; altında bakır olmamalı.
- Sensör köşesi 1.2 mm frezelenmiş yarıkla ESP-01 ve regülatörün ısısından ayrılır.
- IR LED'ler 90° bükülüp ön kenardan dışarı bakar; dıştaki ikisi ±15° açılı.
- 5V → LED → MOSFET hattı en az 0.6 mm; alt katman tamamen GND.
