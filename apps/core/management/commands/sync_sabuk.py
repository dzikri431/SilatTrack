from django.core.management.base import BaseCommand
from django.db import transaction
from apps.core.models import TingkatSabuk
from apps.members.models import AnggotaProfile, RiwayatKenaikanSabuk


class Command(BaseCommand):
    help = "Sinkronisasi urutan 4 tingkat sabuk (Putih, Hijau, Merah, Hitam) dengan aman tanpa konflik UNIQUE constraint"

    def handle(self, *args, **kwargs):
        self.stdout.write("Memulai sinkronisasi tingkat sabuk...")

        with transaction.atomic():
            # 1. Pastikan sabuk Putih ada
            putih, _ = TingkatSabuk.objects.get_or_create(
                nama_sabuk="Putih",
                defaults={
                    "urutan_tingkat": 99,
                    "warna_hex": "#F8FAFC",
                    "min_kehadiran_ukt": 75,
                    "deskripsi": "Tingkat dasar/pemula.",
                }
            )

            # 2. Amankan relasi anggota & riwayat sabuk ke sabuk Putih sementara
            AnggotaProfile.objects.all().update(sabuk_saat_ini=putih)
            RiwayatKenaikanSabuk.objects.all().update(sabuk_asal=putih, sabuk_baru=putih)

            # 3. Hapus semua sabuk lain agar tidak terjadi bentrok UNIQUE pada urutan_tingkat
            TingkatSabuk.objects.exclude(id=putih.id).delete()

            # 4. Beri urutan sementara pada putih agar slot 1-4 bebas
            putih.urutan_tingkat = 100
            putih.save()

            # 5. Daftarkan 4 sabuk resmi dengan urutan 1, 2, 3, 4
            target_belts = [
                {"nama": "Putih", "urutan": 1, "hex": "#F8FAFC", "min": 75, "desc": "Tingkat dasar/pemula. Materi: Kuda-kuda, Pasang 1-4, Pola Langkah, Pukulan Dasar."},
                {"nama": "Hijau", "urutan": 2, "hex": "#22C55E", "min": 80, "desc": "Tingkat pembinaan & teknik. Materi: Tangkisan, Elakan samping, Tendangan Sabit/Lurus/T, Sambung Rintis."},
                {"nama": "Merah", "urutan": 3, "hex": "#EF4444", "min": 85, "desc": "Tingkat mahir & calon pendekar. Materi: Bantingan, Jatuhan, Hindaran Gunting, Jurus Baku IPSI, Tanding."},
                {"nama": "Hitam", "urutan": 4, "hex": "#0F172A", "min": 90, "desc": "Pendekar Muda / Pelatih Madya. Pembinaan mental spiritual, Wasit Juri, Kurikulum Perguruan."},
            ]

            # Update putih ke urutan 1
            putih.urutan_tingkat = 1
            putih.warna_hex = "#F8FAFC"
            putih.min_kehadiran_ukt = 75
            putih.deskripsi = target_belts[0]["desc"]
            putih.save()
            self.stdout.write(" - Sabuk Putih (Tingkat 1): OK")

            # Buat Hijau, Merah, Hitam
            for b in target_belts[1:]:
                obj, created = TingkatSabuk.objects.get_or_create(
                    nama_sabuk=b["nama"],
                    defaults={
                        "urutan_tingkat": b["urutan"],
                        "warna_hex": b["hex"],
                        "min_kehadiran_ukt": b["min"],
                        "deskripsi": b["desc"],
                    }
                )
                if not created:
                    obj.urutan_tingkat = b["urutan"]
                    obj.warna_hex = b["hex"]
                    obj.min_kehadiran_ukt = b["min"]
                    obj.deskripsi = b["desc"]
                    obj.save()
                self.stdout.write(f" - Sabuk {b['nama']} (Tingkat {b['urutan']}): OK")

        self.stdout.write(self.style.SUCCESS("Sinkronisasi 4 tingkat sabuk (Putih, Hijau, Merah, Hitam) sukses 100%!"))
