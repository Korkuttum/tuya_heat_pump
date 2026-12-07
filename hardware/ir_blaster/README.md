# ESP-01 IR Blaster + Sıcaklık/Nem Kartı (rev 1.0)

Yuvarlak, Ø60 mm, 2 katmanlı kart. ESP-01 doğrudan 2×4 sokete takılır. 8 adet 940 nm IR LED kenar boyunca dışa bakar (360°), TSOP38238 IR alıcı kumanda kodlarını öğrenir, SHT40 sıcaklık/nem ölçer. Güç girişi USB-C 5V'tur.

- `index.html`: 3D görünüm, şema, malzeme listesi (tarayıcıda açın)
- `kicad/`: KiCad projesi (şema + yolları çizilmiş PCB)
- `ir-blaster.yaml`: ESPHome yapılandırması

## Pinler

| ESP-01 | Sinyal | Bağlantı |
|---|---|---|
| GPIO0 | SDA | SHT40, 4.7k pull-up |
| GPIO2 | SCL | SHT40, 4.7k pull-up |
| GPIO3 (RX) | IR_TX | 100 Ω → AO3400A kapısı, 10k pull-down |
| GPIO1 (TX) | IR_RX | TSOP38238 çıkışı, 1k seri |

UART pinleri IR'a ayrıldığı için ilk yükleme ESP-01 karttan çıkarılarak yapılır, sonrası OTA.

## Yeniden üretme

```
cd kicad
FREEROUTING=/yol/freerouting-1.9.0.jar tools/build.sh   # şema, yerleşim, otomatik yol, DRC
/usr/bin/python3 tools/make_3d.py                        # ../index.html
/usr/bin/python3 tools/export_fab.py                      # fab/: Gerber zip, BOM, CPL
```

Üretim dosyaları ve güncel fiyat teklifleri: `kicad/fab/` (`FIYAT.md`).

Bağlantılar ve parçalar `kicad/tools/design.py` dosyasında tanımlıdır. Şema ve PCB bu dosyadan üretilir.
