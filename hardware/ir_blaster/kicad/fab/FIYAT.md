# Üretim teklifleri (7 Aralık 2026)

Kart: 2 katman, Ø60 mm (60×60), 1,6 mm FR-4, HASL, yeşil, 5 adet. Kur: 1 USD ≈ 50,98 TL.

## Sadece PCB (boş kart, 5 adet)

| Yer | Nasıl alındı | Fiyat | Kargo | Gümrük | Süre |
|---|---|---|---|---|---|
| Elektromall | `ir_blaster_gerber.zip` yüklendi, sistem 60×60 / 2 katman okudu | **10 USD + KDV = 12 USD ≈ 612 TL** | 1500 TL altı siparişte ücretli | dahil | standart ~4 hafta |
| Elektromall (hızlı) | aynı | 36,60 USD + KDV ≈ 2.240 TL | | dahil | 10–20 gün |
| VEGA PCB | sitedeki sabit kampanya (≤100×100, 2 katman) | 14 USD + KDV ≈ 860 TL | alıcı ödemeli | dahil | |
| SpiFab | sitedeki sabit kampanya | 14,99 USD + KDV + 250 TL kargo ≈ 1.170 TL | 250 TL (DHL eCommerce) | dahil | 2–3 hafta |

Elektromall'ın hesaplayıcısı fiyatı JLCPCB'den çekiyor (`jlc_pcb_campaign`).

## Dizgili (montajlı) kart, 5 adet

- **Malzeme**: VEGA PCB'nin LCSC kataloğundan 17 satır için kod, stok ve fiyat alındı (bom.csv'deki `LCSC Part #`). 5 kart için ≈ 37 USD. Kalan 5 satırla birlikte tahmini **≈ 45 USD**. En pahalı kalem 40 adet TSAL6400 (≈ 18 USD).
- **SpiFab dizgi**: 5 kart için 150 USD + KDV'den başlar. PCB ve malzeme ayrıca eklenir. Toplam tahmini ≈ 210 USD + KDV ≈ 12.800 TL.
- **Elektromall PCBA**: Gerber, BOM ve CPL yükleyince anında fiyat veriyor, ama BOM'daki her parçanın LCSC kodu olmalı. Boş satırlar: C1, J2, SW1, U3. Doldurulunca fiyat alınabilir.
- **VEGA dizgi**: yalnızca teklifle çalışıyor.

## Elle seçilmesi gereken parçalar

- C1: 220 µF / 10 V, 6,3×7,7 SMD stokta yok.
- J2: 2×4 dişi header.
- SW1: KMR221G stokta yok.
- U3: katalogda yalnız SHT40 klonları var, orijinal Sensirion SHT40-AD1B bulunmalı.
