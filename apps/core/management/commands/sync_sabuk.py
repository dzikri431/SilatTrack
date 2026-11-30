from django.core.management.base import BaseCommand
from apps.core.models import TingkatSabuk
from apps.members.models import AnggotaProfile


class Command(BaseCommand):
    help = "Sinkronisasi urutan 4 tingkat sabuk (Putih, Hijau, Merah, Hitam) sesuai standar terbaru"

    def handle(self, *args, **kwargs):
        self.stdout.write("Memulai sinkronisasi tingkat sabuk...")

        # Data sabuk standar resmi SilatTrack
        target_belts = [
            {"nama": "Putih", "urutan": 1, "hex": "#F8FAFC", "min": 75, "desc": "Tingkat dasar/pemula. Materi: Kuda-kuda, Pasang 1-4, Pola Langkah, Pukulan Dasar."},
            {"nama": "Hijau", "urutan": 2, "hex": "#22C55E", "min": 80, "desc": "Tingkat pembinaan & teknik. Materi: Tangkisan, Elakan samping, Tendangan Sabit/Lurus/T, Sambung Rintis."},
            {"nama": "Merah", "urutan": 3, "hex": "#EF4444", "min": 85, "desc": "Tingkat mahir & calon pendekar. Materi: Bantingan, Jatuhan, Hindaran Gunting, Jurus Baku IPSI, Tanding."},
            {"nama": "Hitam", "urutan": 4, "hex": "#0F172A", "min": 90, "desc": "Pendekar Muda / Pelatih Madya. Pembinaan mental spiritual, Wasit Juri, Kurikulum Perguruan."},
        ]

        belt_map = {}
        for b in target_belts:
            obj, created = TingkatSabuk.objects.update_or_create(
                nama_sabuk=b["nama"],
                defaults={
                    "urutan_tingkat": b["urutan"],
                    "warna_hex": b["hex"],
                    "min_kehadiran_ukt": b["min"],
                    "deskripsi": b["desc"],
                }
            )
            belt_map[b["nama"]] = obj
            action_text = "Dibuat" if created else "Diperbarui"
            self.stdout.write(f" - Sabuk {b['nama']} (Tingkat {b['urutan']}): {action_text}")

        # Hapus sabuk legacy (seperti Kuning, Biru, Cokelat jika masih ada dari instalasi lama)
        legacy_belts = TingkatSabuk.objects.exclude(nama_sabuk__in=[b["nama"] for b in target_belts])
        for old_b in legacy_belts:
            # Reassign anggota dengan sabuk lama ke Putih / Hijau yang valid sebelum dihapus
            count = AnggotaProfile.objects.filter(sabuk_saat_ini=old_b).update(sabuk_saat_ini=belt_map["Putih"])
            self.stdout.write(f" - Menghapus sabuk legacy '{old_b.nama_sabuk}' (dialihkan {count} anggota ke Putih)...")
            old_b.delete()

        self.stdout.write(self.style.SUCCESS("Sinkronisasi 4 tingkat sabuk (Putih, Hijau, Merah, Hitam) selesai 100%!"))
