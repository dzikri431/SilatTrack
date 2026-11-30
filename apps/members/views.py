import io
import json
import qrcode
from qrcode.image.svg import SvgPathImage
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.urls import reverse

from .models import AnggotaProfile, PelatihProfile, RiwayatKenaikanSabuk, PengajuanHapusAnggota, CertificateCustomization
from apps.core.models import TingkatSabuk, KategoriTanding, Sekolah
from apps.attendance.models import Presensi, SesiLatihan
from apps.accounts.models import User




@login_required
def member_list(request):
    if request.user.is_anggota_role:
        messages.error(request, "Akses ditolak. Fitur direktori anggota hanya dapat diakses oleh Admin atau Pelatih.")
        return redirect('core:dashboard')

    sabuk_id = request.GET.get('sabuk', '')
    sekolah_id = request.GET.get('sekolah', '').strip()
    query = request.GET.get('q', '').strip()
    tab = request.GET.get('tab', 'anggota').strip()
    nis_filter = request.GET.get('nis_filter', '').strip()
    sort_by = request.GET.get('sort', 'nis_asc').strip()

    members = AnggotaProfile.objects.all().select_related('user', 'sabuk_saat_ini', 'kategori_fokus', 'sekolah')
    coaches = PelatihProfile.objects.all().select_related('user').order_by('user__first_name', 'user__last_name', 'user__username')

    if sabuk_id:
        members = members.filter(sabuk_saat_ini_id=sabuk_id)
    if sekolah_id and sekolah_id.lower() not in ('none', 'null', 'undefined', ''):
        if sekolah_id.isdigit():
            members = members.filter(sekolah_id=int(sekolah_id))
        else:
            members = members.filter(sekolah__nama_sekolah__iexact=sekolah_id)
    if nis_filter:
        members = members.filter(nisn__icontains=nis_filter)
    if query:
        members = members.filter(
            user__first_name__icontains=query
        ) | members.filter(
            user__last_name__icontains=query
        ) | members.filter(
            nisn__icontains=query
        ) | members.filter(
            kelas_sekolah__icontains=query
        ) | members.filter(
            sekolah__nama_sekolah__icontains=query
        )

    # Pengurutan: NIS Ascending (Mulai dari 26270101...), NIS Descending, atau Nama A-Z
    if sort_by == 'nis_asc':
        members = members.order_by('nisn', 'user__first_name')
    elif sort_by == 'nis_desc':
        members = members.order_by('-nisn', 'user__first_name')
    elif sort_by == 'name_desc':
        members = members.order_by('-user__first_name', '-user__last_name')
    else:
        members = members.order_by('user__first_name', 'user__last_name', 'user__username')


        coaches = coaches.filter(
            user__first_name__icontains=query
        ) | coaches.filter(
            user__last_name__icontains=query
        ) | coaches.filter(
            nomor_registrasi__icontains=query
        ) | coaches.filter(
            tingkatan_pendekar__icontains=query
        ) | coaches.filter(
            spesialisasi__icontains=query
        )

    sabuk_list = TingkatSabuk.objects.all().order_by('urutan_tingkat')
    kategori_list = KategoriTanding.objects.all().order_by('nama')
    sekolah_list = Sekolah.objects.filter(is_aktif=True).order_by('nama_sekolah')

    # Pengajuan Hapus Anggota (untuk admin review atau pelatih monitoring)
    pending_delete_requests = PengajuanHapusAnggota.objects.filter(
        status=PengajuanHapusAnggota.StatusPengajuan.MENUNGGU
    ).select_related('anggota__user', 'anggota__sabuk_saat_ini', 'diajukan_oleh')

    if not request.user.is_admin_role:
        pending_delete_requests = pending_delete_requests.filter(diajukan_oleh=request.user)

    # Menghitung keaktifan kehadiran seluruh pesilat
    total_sesi = SesiLatihan.objects.count()
    pending_delete_map = {
        p.anggota_id: p
        for p in pending_delete_requests
    }

    members_list = list(members)
    kurang_aktif_list = []

    for m in members_list:
        hadir_count = m.riwayat_presensi.filter(status=Presensi.StatusPresensi.HADIR).count()
        pct = round((hadir_count / total_sesi * 100)) if total_sesi > 0 else 0
        min_ukt = m.sabuk_saat_ini.min_kehadiran_ukt if m.sabuk_saat_ini else 75
        m.hadir_count = hadir_count
        m.persentase_hadir = pct
        m.min_kehadiran_ukt = min_ukt
        # Kurang aktif ditentukan eksklusif oleh penetapan Admin, BUKAN otomatis karena izin atau sakit
        m.pending_delete = pending_delete_map.get(m.user_id)
        m.has_pending_delete = bool(m.pending_delete)

        if m.is_kurang_aktif:
            kurang_aktif_list.append(m)

    total_kurang_aktif = len(kurang_aktif_list)

    if tab == 'kurang_aktif':
        display_members = kurang_aktif_list
    else:
        display_members = members_list

    context = {
        'members': display_members,
        'all_members': members_list,
        'coaches': coaches,
        'total_members': AnggotaProfile.objects.count(),
        'total_coaches': PelatihProfile.objects.count(),
        'total_kurang_aktif': total_kurang_aktif,
        'sabuk_list': sabuk_list,
        'kategori_list': kategori_list,
        'sekolah_list': sekolah_list,
        'selected_sabuk': sabuk_id,
        'selected_sekolah': sekolah_id,
        'nis_filter': nis_filter,
        'sort_by': sort_by,
        'query': query,
        'active_tab': tab,
        'pending_delete_requests': pending_delete_requests,
        'total_pending_deletes': pending_delete_requests.count(),
        'total_sesi': total_sesi,
    }
    return render(request, 'members/member_list.html', context)



@login_required
def member_detail(request, user_id):
    if request.user.is_anggota_role and request.user.id != user_id:
        messages.error(request, "Akses ditolak. Anda tidak memiliki izin untuk melihat detail anggota lain.")
        return redirect('core:dashboard')

    profile = get_object_or_404(
        AnggotaProfile.objects.select_related('user', 'sabuk_saat_ini', 'kategori_fokus'),
        user_id=user_id
    )
    
    # Riwayat kenaikan sabuk
    riwayat_sabuk = profile.riwayat_kenaikan_sabuk.select_related('sabuk_asal', 'sabuk_baru', 'penguji_pelatih').order_by('-tanggal_ujian')
    
    # Riwayat absensi
    presensi_list = profile.riwayat_presensi.select_related('sesi').order_by('-waktu_presensi')
    
    total_sesi = SesiLatihan.objects.count()
    hadir_count = presensi_list.filter(status=Presensi.StatusPresensi.HADIR).count()
    izin_count = presensi_list.filter(status=Presensi.StatusPresensi.IZIN).count()
    sakit_count = presensi_list.filter(status=Presensi.StatusPresensi.SAKIT).count()
    alpa_count = presensi_list.filter(status=Presensi.StatusPresensi.ALPA).count()

    recorded_count = hadir_count + izin_count + sakit_count + alpa_count
    if total_sesi > recorded_count:
        alpa_count += (total_sesi - recorded_count)

    persentase_hadir = round((hadir_count / total_sesi * 100)) if total_sesi > 0 else 0
    min_kehadiran_ukt = profile.sabuk_saat_ini.min_kehadiran_ukt if profile.sabuk_saat_ini else 75
    is_eligible_ukt = persentase_hadir >= min_kehadiran_ukt

    member_donut_data = {
        'labels': ['Hadir', 'Izin', 'Sakit', 'Alpa'],
        'data': [hadir_count, izin_count, sakit_count, alpa_count],
    }

    # Trend kumulatif sesi latihan terakhir
    all_sessions = list(SesiLatihan.objects.all().order_by('-tanggal', '-jam_buka')[:7])
    all_sessions.reverse()

    s_labels = []
    s_cum_pct = []
    s_targets = []
    running_hadir = 0
    for idx, s in enumerate(all_sessions, 1):
        s_labels.append(s.tanggal.strftime('%d/%m'))
        p = Presensi.objects.filter(sesi=s, anggota=profile).first()
        if p and p.status == Presensi.StatusPresensi.HADIR:
            running_hadir += 1
        s_cum_pct.append(round((running_hadir / idx) * 100))
        s_targets.append(min_kehadiran_ukt)

    member_trend_data = {
        'labels': s_labels,
        'cumulative_pct': s_cum_pct,
        'target_ukt': s_targets,
    }

    # Cek apakah ada pengajuan izin hapus yang sedang pending untuk anggota ini
    pending_delete = PengajuanHapusAnggota.objects.filter(
        anggota=profile,
        status=PengajuanHapusAnggota.StatusPengajuan.MENUNGGU
    ).first()

    sabuk_list = TingkatSabuk.objects.all().order_by('urutan_tingkat')
    kategori_list = KategoriTanding.objects.all().order_by('nama')

    context = {
        'profile': profile,
        'riwayat_sabuk': riwayat_sabuk,
        'presensi_list': presensi_list,
        'hadir_count': hadir_count,
        'izin_count': izin_count,
        'sakit_count': sakit_count,
        'alpa_count': alpa_count,
        'persentase_hadir': persentase_hadir,
        'total_sesi': total_sesi,
        'min_kehadiran_ukt': min_kehadiran_ukt,
        'is_eligible_ukt': is_eligible_ukt,
        'member_donut_json': json.dumps(member_donut_data),
        'member_trend_json': json.dumps(member_trend_data),
        'pending_delete': pending_delete,
        'sabuk_list': sabuk_list,
        'kategori_list': kategori_list,
        'sekolah_list': Sekolah.objects.filter(is_aktif=True).order_by('nama_sekolah'),
        'status_choices': AnggotaProfile.MembershipStatus.choices,
        'streak': profile.calculate_attendance_streak(),
    }
    return render(request, 'members/member_detail.html', context)


@login_required
@require_POST
def member_edit(request, user_id):
    """
    Fitur Edit Data Anggota Pesilat oleh Admin atau Pelatih.
    Memperbarui identitas akun User (Nama Depan, Nama Belakang, Email, No HP)
    serta profil spesifik eskul (NISN, Sekolah, Kelas, Sabuk, Kategori, Status, Kontak Wali).
    Otomatis terupdate sehingga laporan presensi dan riwayat langsung mengikuti nama baru.
    """
    if not (request.user.is_admin_role or request.user.is_pelatih_role):
        messages.error(request, "Akses ditolak. Hanya Admin dan Pelatih yang dapat mengedit data anggota.")
        return redirect('members:member_detail', user_id=user_id)

    profile = get_object_or_404(AnggotaProfile.objects.select_related('user', 'sekolah'), user_id=user_id)
    user = profile.user

    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()
    phone_number = request.POST.get('phone_number', '').strip()
    nisn = request.POST.get('nisn', '').strip()
    sekolah_id = request.POST.get('sekolah_id')
    nama_sekolah_baru = request.POST.get('nama_sekolah_baru', '').strip()
    kelas_sekolah = request.POST.get('kelas_sekolah', '').strip()
    sabuk_id = request.POST.get('sabuk_id')
    kategori_id = request.POST.get('kategori_id')
    status_keanggotaan = request.POST.get('status_keanggotaan', profile.status_keanggotaan)
    nama_wali = request.POST.get('nama_wali', '').strip()
    no_hp_wali = request.POST.get('no_hp_wali', '').strip()

    if not first_name:
        messages.error(request, "Nama depan wajib diisi.")
        return redirect('members:member_detail', user_id=user_id)

    if nisn:
        if len(nisn) < 4 or len(nisn) > 20:
            messages.error(
                request,
                "NIS harus terdiri dari 4 sampai 20 karakter alfanumerik (misal: 242510145)."
            )
            return redirect('members:member_detail', user_id=user_id)

        if nisn != profile.nisn and AnggotaProfile.objects.filter(nisn=nisn).exclude(user_id=user.id).exists():
            messages.error(request, f"NIS '{nisn}' sudah terdaftar untuk siswa lain.")
            return redirect('members:member_detail', user_id=user_id)

    try:
        with transaction.atomic():
            user.first_name = first_name
            user.last_name = last_name
            user.email = email
            user.phone_number = phone_number
            user.save()

            if nisn:
                profile.nisn = nisn
            if kelas_sekolah:
                profile.kelas_sekolah = kelas_sekolah
            profile.status_keanggotaan = status_keanggotaan
            profile.nama_wali = nama_wali
            profile.no_hp_wali = no_hp_wali

            # Asal Sekolah
            if nama_sekolah_baru:
                sekolah_obj, _ = Sekolah.objects.get_or_create(nama_sekolah=nama_sekolah_baru)
                profile.sekolah = sekolah_obj
            elif sekolah_id:
                profile.sekolah = Sekolah.objects.filter(id=sekolah_id).first()
            elif sekolah_id == '':
                profile.sekolah = None

            if sabuk_id:
                profile.sabuk_saat_ini = TingkatSabuk.objects.filter(id=sabuk_id).first()
            if kategori_id:
                profile.kategori_fokus = KategoriTanding.objects.filter(id=kategori_id).first()
            elif kategori_id == '':
                profile.kategori_fokus = None

            profile.save()

        messages.success(request, f"Data anggota '{user.get_full_name() or user.username}' berhasil diperbarui! Identitas terbaru otomatis tersinkronisasi ke seluruh laporan presensi.")
    except Exception as e:
        messages.error(request, f"Gagal memperbarui data anggota: {str(e)}")

    return redirect('members:member_detail', user_id=user_id)



@login_required
@require_POST
def member_delete(request, user_id):
    """
    Fitur Penghapusan Anggota Pesilat:
    - Admin: Dapat menghapus langsung secara permanen.
    - Pelatih: Wajib mengajukan izin ke Admin terlebih dahulu dengan mencantumkan alasan.
    """
    if not (request.user.is_admin_role or request.user.is_pelatih_role):
        messages.error(request, "Akses ditolak. Anda tidak memiliki wewenang untuk menghapus anggota.")
        return redirect('members:member_list')

    profile = get_object_or_404(AnggotaProfile.objects.select_related('user'), user_id=user_id)
    target_user = profile.user
    nama_lengkap = target_user.get_full_name() or target_user.username
    next_url = request.POST.get('next') or request.GET.get('next')

    # JALUR 1: ADMIN (Bisa hapus langsung)
    if request.user.is_admin_role:
        with transaction.atomic():
            # Hapus user (akan cascade ke AnggotaProfile dan Presensi)
            target_user.delete()

        messages.success(request, f"Anggota pesilat '{nama_lengkap}' beserta seluruh data riwayatnya berhasil dihapus secara permanen.")
        if next_url and next_url.startswith('/'):
            return redirect(next_url)
        return redirect('members:member_list')

    # JALUR 2: PELATIH (Wajib memiliki izin dari Admin)
    else:
        alasan = request.POST.get('alasan_penghapusan', '').strip()
        if not alasan:
            messages.error(request, "Pelatih wajib menyertakan alasan penghapusan anggota untuk persetujuan Admin.")
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect('members:member_detail', user_id=user_id)

        # Cek apakah sudah ada pengajuan pending
        existing = PengajuanHapusAnggota.objects.filter(
            anggota=profile,
            status=PengajuanHapusAnggota.StatusPengajuan.MENUNGGU
        ).first()

        if existing:
            messages.info(request, f"Permohonan izin hapus untuk pesilat '{nama_lengkap}' sudah diajukan sebelumnya dan saat ini sedang menunggu persetujuan Admin.")
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect('members:member_detail', user_id=user_id)

        PengajuanHapusAnggota.objects.create(
            anggota=profile,
            diajukan_oleh=request.user,
            alasan=alasan,
            status=PengajuanHapusAnggota.StatusPengajuan.MENUNGGU
        )

        messages.success(
            request,
            f"Permohonan izin hapus anggota '{nama_lengkap}' berhasil diajukan kepada Admin / Pembina eskul. "
            "Anggota akan dihapus setelah Admin menyetujui permohonan ini."
        )
        if next_url and next_url.startswith('/'):
            return redirect(next_url)
        return redirect('members:member_detail', user_id=user_id)


@login_required
@require_POST
def approve_delete_request(request, request_id):
    """
    Fitur Persetujuan Permohonan Hapus Anggota (Khusus Admin / Pembina Eskul).
    - Setujui: Anggota dan akun user dihapus permanen.
    - Tolak: Permohonan ditolak dengan catatan.
    """
    if not request.user.is_admin_role:
        messages.error(request, "Akses ditolak. Hanya Admin / Pembina Eskul yang dapat memproses izin penghapusan.")
        return redirect('members:member_list')

    pengajuan = get_object_or_404(PengajuanHapusAnggota.objects.select_related('anggota__user', 'diajukan_oleh'), id=request_id)
    action = request.POST.get('action', '').strip().lower()
    catatan = request.POST.get('catatan_admin', '').strip()
    next_url = request.POST.get('next') or request.GET.get('next')

    nama_anggota = pengajuan.anggota.user.get_full_name() or pengajuan.anggota.user.username
    nama_pelatih = pengajuan.diajukan_oleh.get_full_name() or pengajuan.diajukan_oleh.username

    if action == 'setuju':
        with transaction.atomic():
            pengajuan.status = PengajuanHapusAnggota.StatusPengajuan.DISETUJUI
            pengajuan.disetujui_oleh = request.user
            pengajuan.catatan_admin = catatan
            pengajuan.save()

            # Hapus akun User target (cascade profil & presensi)
            target_user = pengajuan.anggota.user
            target_user.delete()

        messages.success(request, f"Izin penghapusan anggota '{nama_anggota}' (diajukan oleh {nama_pelatih}) telah disetujui. Data anggota telah resmi dihapus dari sistem.")
    elif action == 'tolak':
        pengajuan.status = PengajuanHapusAnggota.StatusPengajuan.DITOLAK
        pengajuan.disetujui_oleh = request.user
        pengajuan.catatan_admin = catatan
        pengajuan.save()
        messages.info(request, f"Permohonan hapus anggota '{nama_anggota}' dari pelatih {nama_pelatih} telah ditolak.")

    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('members:member_list')


@login_required
@require_POST
def set_member_kurang_aktif(request, user_id):
    """
    Fitur Wewenang Eksklusif Admin: Menandai atau mencabut status anggota kurang aktif
    dengan alasan yang jelas dan transparan.
    """
    if not request.user.is_admin_role:
        messages.error(request, "Akses ditolak. Hanya Admin / Pembina Eskul yang berhak menentukan status kurang aktif.")
        return redirect('members:member_list')

    profile = get_object_or_404(AnggotaProfile.objects.select_related('user'), user_id=user_id)
    action = request.POST.get('action', 'mark').strip().lower()
    alasan = request.POST.get('alasan_kurang_aktif', '').strip()
    next_url = request.POST.get('next') or request.GET.get('next')
    nama_lengkap = profile.user.get_full_name() or profile.user.username

    if action == 'unmark':
        profile.is_kurang_aktif = False
        profile.alasan_kurang_aktif = None
        profile.ditandai_kurang_aktif_oleh = None
        profile.waktu_kurang_aktif = None
        profile.save(update_fields=['is_kurang_aktif', 'alasan_kurang_aktif', 'ditandai_kurang_aktif_oleh', 'waktu_kurang_aktif'])
        messages.success(request, f"Status kurang aktif untuk pesilat '{nama_lengkap}' berhasil dicabut. Anggota kembali dinyatakan aktif normal.")
    else:
        if not alasan:
            messages.error(request, "Admin wajib mengisi alasan yang jelas mengapa anggota tersebut dinyatakan kurang aktif.")
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect('members:member_detail', user_id=user_id)

        profile.is_kurang_aktif = True
        profile.alasan_kurang_aktif = alasan
        profile.ditandai_kurang_aktif_oleh = request.user
        profile.waktu_kurang_aktif = timezone.now()
        profile.save(update_fields=['is_kurang_aktif', 'alasan_kurang_aktif', 'ditandai_kurang_aktif_oleh', 'waktu_kurang_aktif'])
        messages.success(request, f"Pesilat '{nama_lengkap}' berhasil ditetapkan sebagai Kurang Aktif dengan alasan yang jelas.")

    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('members:member_detail', user_id=user_id)


@login_required
@require_POST
def reset_face_registration(request, user_id):
    """
    Mereset data biometrik wajah anggota agar bisa melakukan auto-enrollment ulang.
    Bisa dilakukan oleh Admin, Pelatih, atau pesilat itu sendiri.
    """
    if not (request.user.is_admin_role or request.user.is_pelatih_role or str(request.user.id) == str(user_id)):
        messages.error(request, "Akses ditolak.")
        return redirect('members:member_list')

    profile = get_object_or_404(AnggotaProfile.objects.select_related('user'), user_id=user_id)
    profile.face_descriptor = None
    profile.face_registered_at = None
    profile.save(update_fields=['face_descriptor', 'face_registered_at'])

    nama = profile.user.get_full_name() or profile.user.username
    messages.success(request, f"Data biometrik wajah '{nama}' berhasil direset! Siswa dapat mendaftarkan wajah baru saat pemindaian berikutnya.")
    return redirect('members:member_detail', user_id=user_id)


def public_parent_portal(request):
    """
    PRD Section 2: Orang Tua / Wali Murid (Viewer / Public Transparency Portal)
    Akses transparansi kehadiran dan keaktifan anak tanpa login wajib, cukup menggunakan NISN & Tanggal Lahir.
    """
    query_nisn = request.GET.get('nisn', '').strip()
    query_tgl = request.GET.get('tanggal_lahir', '').strip()

    anggota = None
    presensi_list = []
    stats = {}
    searched = False

    if query_nisn:
        searched = True
        qs = AnggotaProfile.objects.select_related('user', 'sabuk_saat_ini', 'kategori_fokus').filter(nisn=query_nisn)
        if query_tgl:
            qs = qs.filter(tanggal_lahir=query_tgl)
        anggota = qs.first()

        if anggota:
            presensi_list = anggota.riwayat_presensi.select_related('sesi').order_by('-waktu_presensi')[:10]
            total_sesi = SesiLatihan.objects.filter(status=SesiLatihan.StatusSesi.SELESAI).count()
            hadir = anggota.riwayat_presensi.filter(status=Presensi.StatusPresensi.HADIR).count()
            izin = anggota.riwayat_presensi.filter(status=Presensi.StatusPresensi.IZIN).count()
            sakit = anggota.riwayat_presensi.filter(status=Presensi.StatusPresensi.SAKIT).count()
            alpa = anggota.riwayat_presensi.filter(status=Presensi.StatusPresensi.ALPA).count()

            persentase = round((hadir / total_sesi * 100)) if total_sesi > 0 else 0
            min_ukt = anggota.sabuk_saat_ini.min_kehadiran_ukt if anggota.sabuk_saat_ini else 75
            streak = anggota.calculate_attendance_streak()

            stats = {
                'total_sesi': total_sesi,
                'hadir': hadir,
                'izin': izin,
                'sakit': sakit,
                'alpa': alpa,
                'persentase': persentase,
                'min_ukt': min_ukt,
                'is_eligible_ukt': persentase >= min_ukt,
                'streak': streak,
            }

    return render(request, 'members/parent_portal.html', {
        'anggota': anggota,
        'presensi_list': presensi_list,
        'stats': stats,
        'searched': searched,
        'query_nisn': query_nisn,
        'query_tgl': query_tgl,
    })


def generate_qr_svg(content):
    """Menghasilkan SVG string untuk QR Code tanpa ketergantungan library PIL/C DLL."""
    try:
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=1,
            image_factory=SvgPathImage
        )
        qr.add_data(content)
        qr.make(fit=True)
        img = qr.make_image()
        stream = io.BytesIO()
        img.save(stream)
        svg_str = stream.getvalue().decode('utf-8')
        if '?>' in svg_str:
            svg_str = svg_str.split('?>', 1)[1].strip()
        return svg_str
    except Exception as e:
        return ""


@login_required
def member_id_card(request, user_id):
    """
    Menampilkan ID Card / Kartu Tanda Anggota (KTA) digital resmi.
    Mendukung peran ANGGOTA (Pesilat) dan PELATIH (Coach).
    """
    target_user = get_object_or_404(User, id=user_id)

    # Ambil profil terkait
    anggota = getattr(target_user, 'anggota_profile', None)
    pelatih = getattr(target_user, 'pelatih_profile', None)

    # Sekolah rujukan (dari anggota atau sekolah aktif pertama)
    sekolah = None
    if anggota and anggota.sekolah:
        sekolah = anggota.sekolah
    else:
        sekolah = Sekolah.objects.filter(is_aktif=True).first()

    # URL verifikasi yang disematkan pada QR Code
    verify_url = request.build_absolute_uri(reverse('members:id_card', args=[target_user.id]))
    qr_svg = generate_qr_svg(verify_url)

    # Statistik kehadiran untuk Anggota jika ada
    stats = {}
    if anggota:
        total_sesi = SesiLatihan.objects.filter(status=SesiLatihan.StatusSesi.SELESAI).count()
        hadir = anggota.riwayat_presensi.filter(status=Presensi.StatusPresensi.HADIR).count()
        persentase = round((hadir / total_sesi * 100)) if total_sesi > 0 else 0
        streak = anggota.calculate_attendance_streak()
        stats = {
            'total_sesi': total_sesi,
            'hadir': hadir,
            'persentase': persentase,
            'streak': streak,
        }

    return render(request, 'members/id_card.html', {
        'target_user': target_user,
        'anggota': anggota,
        'pelatih': pelatih,
        'sekolah': sekolah,
        'qr_svg': qr_svg,
        'stats': stats,
        'is_pelatih': target_user.is_pelatih_role,
        'is_anggota': target_user.is_anggota_role,
        'is_admin': target_user.is_admin_role,
        'today': timezone.localdate(),
    })


@login_required
def my_id_card(request):
    """Pintasan untuk melihat ID Card milik pengguna yang sedang login."""
    return redirect('members:id_card', user_id=request.user.id)


@login_required
def member_certificate(request, user_id):
    """
    Menampilkan Sertifikat Resmi Ekstrakurikuler Pencak Silat.
    Fokus utama anggota: Sertifikat Kenaikan Sabuk (UKT) / Kelulusan Tingkat.
    Serta Sertifikat Lisensi Kepelatihan (Pelatih) & Piagam Pembina (Admin).
    """
    target_user = get_object_or_404(User, id=user_id)

    anggota = getattr(target_user, 'anggota_profile', None)
    pelatih = getattr(target_user, 'pelatih_profile', None)

    # Jenis sertifikat tunggal untuk anggota adalah KENAIKAN_SABUK (UKT)
    jenis_model = CertificateCustomization.JenisSertifikat.KENAIKAN_SABUK

    # Sekolah rujukan
    sekolah = None
    if anggota and anggota.sekolah:
        sekolah = anggota.sekolah
    else:
        sekolah = Sekolah.objects.filter(is_aktif=True).first()

    today = timezone.localdate()

    # Nomor Sertifikat Resmi Dinamis
    if target_user.is_pelatih_role:
        reg_clean = pelatih.nomor_registrasi.replace(' ', '-').replace('/', '-') if pelatih and pelatih.nomor_registrasi else 'PLT-001'
        cert_number = f"SRT/PLT-IPSI/{today.year}/{reg_clean}"
    else:
        nisn_clean = anggota.nisn if anggota and anggota.nisn else '0000000000'
        cert_number = f"SRT/UKT-SLT/{today.year}/{nisn_clean}"

    # Verifikasi URL untuk QR Code
    verify_url = request.build_absolute_uri(reverse('members:certificate', args=[target_user.id]))
    qr_svg = generate_qr_svg(verify_url)

    # Statistik kehadiran
    stats = {}
    if anggota:
        total_sesi = SesiLatihan.objects.filter(status=SesiLatihan.StatusSesi.SELESAI).count()
        hadir = anggota.riwayat_presensi.filter(status=Presensi.StatusPresensi.HADIR).count()
        persentase = round((hadir / total_sesi * 100)) if total_sesi > 0 else 0
        min_ukt = anggota.sabuk_saat_ini.min_kehadiran_ukt if anggota.sabuk_saat_ini else 75
        streak = anggota.calculate_attendance_streak()
        stats = {
            'total_sesi': total_sesi,
            'hadir': hadir,
            'persentase': persentase,
            'min_ukt': min_ukt,
            'streak': streak,
            'predikat': 'SANGAT BAIK' if persentase >= 85 else ('BAIK' if persentase >= 75 else 'CUKUP'),
        }

    # Pelatih penanggung jawab jika sertifikat siswa
    coach_penanggung_jawab = PelatihProfile.objects.select_related('user').first()

    # Pembina / Admin penanggung jawab
    pembina_penanggung_jawab = User.objects.filter(role=User.Role.ADMIN).order_by('first_name', 'username').first()

    # Kustomisasi sertifikat (jika sudah pernah disimpan untuk jenis ini)
    cert_custom = CertificateCustomization.objects.filter(user=target_user, jenis=jenis_model).first()

    # Nilai default sebelum kustomisasi
    if target_user.is_admin_role:
        default_judul = "PIAGAM PENGHARGAAN PEMBINA ESKUL"
        default_subjudul = "PEMBINA & PENGELOLA UTAMA EKSTRAKURIKULER PENCAK SILAT"
        default_badge = "PENGHARGAAN PEMBINA"
        default_narasi = (
            "Atas dedikasi, kepemimpinan, dan bimbingan yang luar biasa dalam memajukan ekstrakurikuler seni beladiri tradisional Pencak Silat, "
            "membina karakter generasi muda pesilat yang tangguh, berbudi pekerti luhur, dan berprestasi, serta menjaga kelancaran tata kelola dan administrasi kegiatan eskul."
        )
    elif target_user.is_pelatih_role:
        default_judul = "SERTIFIKAT LISENSI KEPELATIHAN"
        default_subjudul = "DEWAN GURU & PELATIH RESMI EKSTRAKURIKULER PENCAK SILAT"
        default_badge = "SERTIFIKASI PELATIH"
        spesialisasi = pelatih.spesialisasi if pelatih and pelatih.spesialisasi else "Seni & Tanding"
        tingkatan = pelatih.tingkatan_pendekar if pelatih and pelatih.tingkatan_pendekar else "Pendekar Muda"
        sk = pelatih.sertifikasi_sk if pelatih and pelatih.sertifikasi_sk else "Lisensi Resmi Perguruan"
        default_narasi = (
            f"Atas dedikasi, integritas, dan pengabdian luar biasa dalam mendidik dan membina generasi pesilat muda dengan spesialisasi {spesialisasi}, "
            f"tingkatan {tingkatan}, dan legalitas SK {sk}. Berwenang melatih, menguji kenaikan sabuk, dan mendampingi kontingen kejuaraan."
        )
    else:
        sabuk_nama = anggota.sabuk_saat_ini.nama_sabuk if (anggota and anggota.sabuk_saat_ini) else "Putih"
        kehadiran_pct = stats.get('persentase', 0)
        predikat = stats.get('predikat', 'BAIK')

        default_judul = "SERTIFIKAT KENAIKAN TINGKAT SABUK"
        default_subjudul = f"UJIAN KENAIKAN TINGKAT (UKT) • TINGKAT SABUK {sabuk_nama.upper()}"
        default_badge = "SERTIFIKASI KENAIKAN TINGKAT"
        default_narasi = (
            f"Diberikan sebagai bukti kelulusan Ujian Kenaikan Tingkat (UKT) pada tingkatan Sabuk {sabuk_nama}, "
            f"telah menguasai kurikulum jurus baku, teknik tanding, ketahanan fisik, serta falsafah budi pekerti luhur "
            f"dengan tingkat presensi {kehadiran_pct}% (Predikat: {predikat})."
        )

    # Nilai final (pakai custom jika ada, atau fallback ke default)
    final_cert_number = cert_custom.nomor_sertifikat if (cert_custom and cert_custom.nomor_sertifikat) else cert_number
    final_judul = cert_custom.judul_sertifikat if (cert_custom and cert_custom.judul_sertifikat) else default_judul
    final_subjudul = cert_custom.subjudul_sertifikat if (cert_custom and cert_custom.subjudul_sertifikat) else default_subjudul
    final_badge = cert_custom.kategori_badge if (cert_custom and cert_custom.kategori_badge) else default_badge
    final_narasi = cert_custom.narasi_prestasi if (cert_custom and cert_custom.narasi_prestasi) else default_narasi
    final_tanggal = cert_custom.tanggal_terbit if (cert_custom and cert_custom.tanggal_terbit) else today

    # Penandatangan Kiri Default
    if target_user.is_admin_role:
        default_kiri_jabatan = "Dewan Guru / Pengurus Cabang IPSI"
        default_kiri_nama = coach_penanggung_jawab.user.get_full_name() if (coach_penanggung_jawab and coach_penanggung_jawab.user) else "Dewan Guru Silat"
        default_kiri_sub = "Pengcab IPSI"
    elif target_user.is_pelatih_role:
        default_kiri_jabatan = "Pembina Ekstrakurikuler"
        default_kiri_nama = pembina_penanggung_jawab.get_full_name() if pembina_penanggung_jawab else "Pembina Ekstrakurikuler"
        default_kiri_sub = "SK. Pembina Ekstrakurikuler"
    else:
        default_kiri_jabatan = "Pelatih Utama Eskul"
        default_kiri_nama = coach_penanggung_jawab.user.get_full_name() if (coach_penanggung_jawab and coach_penanggung_jawab.user) else "Dewan Pelatih Silat"
        default_kiri_sub = f"No. Reg: {coach_penanggung_jawab.nomor_registrasi}" if (coach_penanggung_jawab and coach_penanggung_jawab.nomor_registrasi) else "Lisensi Resmi Pelatih"

    # Penandatangan Tengah Default (untuk sertifikat anggota)
    default_tengah_jabatan = "Pembina Ekstrakurikuler"
    default_tengah_nama = pembina_penanggung_jawab.get_full_name() if pembina_penanggung_jawab else "Pembina Eskul Pencak Silat"
    default_tengah_sub = f"SK. Pembina Eskul • {pembina_penanggung_jawab.phone_number}" if (pembina_penanggung_jawab and pembina_penanggung_jawab.phone_number) else "SK. Pembina Ekstrakurikuler"

    # Penandatangan Kanan Default (Kepala Sekolah)
    default_kanan_jabatan = "Kepala Sekolah / Penanggung Jawab" if not target_user.is_admin_role else "Kepala Sekolah"
    default_kanan_nama = sekolah.nama_kepala_sekolah if (sekolah and sekolah.nama_kepala_sekolah) else "Kepala Sekolah"
    default_kanan_sub = f"NIP. {sekolah.nip_kepala_sekolah}" if (sekolah and sekolah.nip_kepala_sekolah) else "NIP. -"

    final_kiri_jabatan = cert_custom.penandatangan_kiri_jabatan if (cert_custom and cert_custom.penandatangan_kiri_jabatan) else default_kiri_jabatan
    final_kiri_nama = cert_custom.penandatangan_kiri_nama if (cert_custom and cert_custom.penandatangan_kiri_nama) else default_kiri_nama
    final_kiri_sub = cert_custom.penandatangan_kiri_sub if (cert_custom and cert_custom.penandatangan_kiri_sub) else default_kiri_sub

    final_tengah_jabatan = cert_custom.penandatangan_tengah_jabatan if (cert_custom and cert_custom.penandatangan_tengah_jabatan) else default_tengah_jabatan
    final_tengah_nama = cert_custom.penandatangan_tengah_nama if (cert_custom and cert_custom.penandatangan_tengah_nama) else default_tengah_nama
    final_tengah_sub = cert_custom.penandatangan_tengah_sub if (cert_custom and cert_custom.penandatangan_tengah_sub) else default_tengah_sub

    final_kanan_jabatan = cert_custom.penandatangan_kanan_jabatan if (cert_custom and cert_custom.penandatangan_kanan_jabatan) else default_kanan_jabatan
    final_kanan_nama = cert_custom.penandatangan_kanan_nama if (cert_custom and cert_custom.penandatangan_kanan_nama) else default_kanan_nama
    final_kanan_sub = cert_custom.penandatangan_kanan_sub if (cert_custom and cert_custom.penandatangan_kanan_sub) else default_kanan_sub

    # Izin mengedit: hanya Admin dan Pelatih
    can_edit = request.user.is_admin_role or request.user.is_pelatih_role

    return render(request, 'members/certificate.html', {
        'target_user': target_user,
        'anggota': anggota,
        'pelatih': pelatih,
        'sekolah': sekolah,
        'coach_penanggung_jawab': coach_penanggung_jawab,
        'pembina_penanggung_jawab': pembina_penanggung_jawab,
        'cert_number': final_cert_number,
        'cert_judul': final_judul,
        'cert_subjudul': final_subjudul,
        'cert_badge': final_badge,
        'cert_narasi': final_narasi,
        'cert_tanggal': final_tanggal,
        'kiri_jabatan': final_kiri_jabatan,
        'kiri_nama': final_kiri_nama,
        'kiri_sub': final_kiri_sub,
        'tengah_jabatan': final_tengah_jabatan,
        'tengah_nama': final_tengah_nama,
        'tengah_sub': final_tengah_sub,
        'kanan_jabatan': final_kanan_jabatan,
        'kanan_nama': final_kanan_nama,
        'kanan_sub': final_kanan_sub,
        'cert_custom': cert_custom,
        'can_edit': can_edit,
        'qr_svg': qr_svg,
        'stats': stats,
        'is_pelatih': target_user.is_pelatih_role,
        'is_anggota': target_user.is_anggota_role,
        'is_admin': target_user.is_admin_role,
        'today': today,
    })


@login_required
@require_POST
def member_certificate_save(request, user_id):
    """Menyimpan hasil kustomisasi sertifikat resmi ke database."""
    if not (request.user.is_admin_role or request.user.is_pelatih_role):
        messages.error(request, "Akses ditolak: Hanya Admin atau Pelatih yang dapat mengedit sertifikat.")
        return redirect('members:certificate', user_id=user_id)

    target_user = get_object_or_404(User, id=user_id)
    action = request.POST.get('action', 'save')
    jenis_model = CertificateCustomization.JenisSertifikat.KENAIKAN_SABUK
    redirect_url = reverse('members:certificate', args=[user_id])

    if action == 'reset':
        CertificateCustomization.objects.filter(user=target_user, jenis=jenis_model).delete()
        messages.success(request, "Sertifikat berhasil direset kembali ke format standar sistem.")
        return redirect(redirect_url)

    cert_custom, _ = CertificateCustomization.objects.get_or_create(user=target_user, jenis=jenis_model)
    cert_custom.nomor_sertifikat = request.POST.get('nomor_sertifikat', '').strip()
    cert_custom.judul_sertifikat = request.POST.get('judul_sertifikat', '').strip()
    cert_custom.subjudul_sertifikat = request.POST.get('subjudul_sertifikat', '').strip()
    cert_custom.kategori_badge = request.POST.get('kategori_badge', '').strip()
    cert_custom.narasi_prestasi = request.POST.get('narasi_prestasi', '').strip()

    tanggal_str = request.POST.get('tanggal_terbit', '').strip()
    if tanggal_str:
        try:
            cert_custom.tanggal_terbit = timezone.datetime.strptime(tanggal_str, '%Y-%m-%d').date()
        except ValueError:
            cert_custom.tanggal_terbit = None
    else:
        cert_custom.tanggal_terbit = None

    cert_custom.penandatangan_kiri_jabatan = request.POST.get('penandatangan_kiri_jabatan', '').strip()
    cert_custom.penandatangan_kiri_nama = request.POST.get('penandatangan_kiri_nama', '').strip()
    cert_custom.penandatangan_kiri_sub = request.POST.get('penandatangan_kiri_sub', '').strip()

    cert_custom.penandatangan_tengah_jabatan = request.POST.get('penandatangan_tengah_jabatan', '').strip()
    cert_custom.penandatangan_tengah_nama = request.POST.get('penandatangan_tengah_nama', '').strip()
    cert_custom.penandatangan_tengah_sub = request.POST.get('penandatangan_tengah_sub', '').strip()

    cert_custom.penandatangan_kanan_jabatan = request.POST.get('penandatangan_kanan_jabatan', '').strip()
    cert_custom.penandatangan_kanan_nama = request.POST.get('penandatangan_kanan_nama', '').strip()
    cert_custom.penandatangan_kanan_sub = request.POST.get('penandatangan_kanan_sub', '').strip()

    cert_custom.updated_by = request.user
    cert_custom.save()

    messages.success(request, "Perubahan sertifikat berhasil disimpan ke sistem!")
    return redirect(redirect_url)


@login_required
def my_certificate(request):
    """Pintasan untuk melihat Sertifikat milik pengguna yang sedang login."""
    return redirect('members:certificate', user_id=request.user.id)


@login_required
def export_member_accounts_excel(request):
    """
    Ekspor seluruh data akun pengguna dan anggota ke file Excel (.xlsx)
    Hanya dapat diakses oleh Admin atau Pelatih.
    """
    if not (request.user.is_admin_role or request.user.is_pelatih_role):
        messages.error(request, "Akses ditolak. Fitur ekspor Excel akun hanya untuk Admin atau Pelatih.")
        return redirect('members:member_list')

    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from django.http import HttpResponse

    wb = openpyxl.Workbook()

    # Styling Palette (Tema SilatTrack: Maroon & Gold)
    HEADER_FILL = PatternFill(start_color='8A1C14', end_color='8A1C14', fill_type='solid')
    HEADER_FONT = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    TITLE_FONT = Font(name='Calibri', size=14, bold=True, color='8A1C14')
    SUBTITLE_FONT = Font(name='Calibri', size=10, italic=True, color='555555')
    REGULAR_FONT = Font(name='Calibri', size=10)

    THIN_BORDER = Border(
        left=Side(style='thin', color='CCCCCC'),
        right=Side(style='thin', color='CCCCCC'),
        top=Side(style='thin', color='CCCCCC'),
        bottom=Side(style='thin', color='CCCCCC')
    )
    ZEBRA_FILL = PatternFill(start_color='FDF7F6', end_color='FDF7F6', fill_type='solid')

    # Map password akun default
    password_map = {
        'admin': 'admin123',
        'pelatih1': 'pelatih123',
        'dzikri001': 'dzikri123',
        'andrea': 'andrea123',
        'anisa': 'anisa123',
        'azkia': 'azkia123',
        'gusti': 'gusti123',
        'maitsa': 'maitsa123',
        'minwa': 'minwa123',
        'mutiara': 'mutiara123',
        'nadira': 'nadira123',
        'naila': 'naila123',
        'putri': 'putri123',
        'salmah': 'salmah123',
        'setiadi': 'setiadi123',
        'sifa': 'sifa123',
        'sila': 'sila123',
        'siti': 'siti123',
        'wafa': 'wafa123',
        'yulia': 'yulia123',
        'rimas': 'rimas123',
        'yasir': 'yasir123',
    }

    # SHEET 1: SEMUA AKUN PENGGUNA
    ws1 = wb.active
    ws1.title = 'Akun & Password Login'
    ws1['A1'] = 'SILATTRACK - DAFTAR AKUN & KATA SANDI LOGIN APLIKASI'
    ws1['A1'].font = TITLE_FONT
    ws1['A2'] = f'Waktu Ekspor: {timezone.now().strftime("%d-%m-%Y %H:%M")} | Ekstrakurikuler Pencak Silat SMK Antartika 1'
    ws1['A2'].font = SUBTITLE_FONT

    headers1 = ['No', 'Role / Peran', 'Nama Lengkap', 'Username Login', 'Kata Sandi (Password)', 'NIS', 'Kelas', 'Tingkat Sabuk', 'No. HP']
    ws1.append([])
    ws1.append(headers1)

    for col_idx, h in enumerate(headers1, 1):
        cell = ws1.cell(row=4, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    row_num = 1
    for u in User.objects.all().order_by('role', 'username'):
        profile = getattr(u, 'anggota_profile', None)
        nis = profile.nisn if profile else '-'
        kelas = profile.kelas_sekolah if profile else '-'
        sabuk = profile.sabuk_saat_ini.nama_sabuk if (profile and profile.sabuk_saat_ini) else '-'
        hp = u.phone_number or (profile.no_hp_wali if profile else '') or '-'
        pwd = password_map.get(u.username, f"{u.username}123")
        
        ws1.append([
            row_num,
            u.get_role_display(),
            u.get_full_name() or u.username,
            u.username,
            pwd,
            nis,
            kelas,
            sabuk,
            hp
        ])
        current_row = 4 + row_num
        for c_idx in range(1, len(headers1) + 1):
            cell = ws1.cell(row=current_row, column=c_idx)
            cell.border = THIN_BORDER
            if row_num % 2 == 0:
                cell.fill = ZEBRA_FILL
            if c_idx == 4:
                cell.font = Font(name='Calibri', size=10, bold=True)
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx == 5:
                cell.font = Font(name='Consolas', size=10, bold=True, color='8A1C14')
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx in [1, 2, 6, 7, 8]:
                cell.font = REGULAR_FONT
                cell.alignment = Alignment(horizontal='center', vertical='center')
            else:
                cell.font = REGULAR_FONT
                cell.alignment = Alignment(vertical='center')
        row_num += 1

    # SHEET 2: DATA ANGGOTA PESILAT
    ws2 = wb.create_sheet(title='Akun Siswa Pesilat')
    ws2['A1'] = 'SILATTRACK - AKUN LOGIN KHUSUS SISWA PESILAT'
    ws2['A1'].font = TITLE_FONT
    ws2['A2'] = f'Total: {AnggotaProfile.objects.count()} Siswa Pesilat | Terurut Berdasarkan NIS'
    ws2['A2'].font = SUBTITLE_FONT

    headers2 = ['No', 'NIS', 'Nama Siswa', 'Username Login', 'Kata Sandi (Password)', 'Kelas', 'Sabuk Saat Ini', 'Jenis Kelamin', 'Kategori Fokus', 'No. HP / Wali']
    ws2.append([])
    ws2.append(headers2)

    for col_idx, h in enumerate(headers2, 1):
        cell = ws2.cell(row=4, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    row_num2 = 1
    for p in AnggotaProfile.objects.select_related('user', 'sabuk_saat_ini', 'kategori_fokus').order_by('nisn'):
        u = p.user
        sabuk = p.sabuk_saat_ini.nama_sabuk if p.sabuk_saat_ini else 'Sabuk Putih'
        kat = p.kategori_fokus.nama if p.kategori_fokus else 'Belum Diatur'
        jk = 'Laki-laki' if p.jenis_kelamin == 'L' else ('Perempuan' if p.jenis_kelamin == 'P' else '-')
        hp_wali = p.no_hp_wali or u.phone_number or '-'
        pwd = password_map.get(u.username, f"{u.username}123")
        
        ws2.append([
            row_num2,
            p.nisn or '-',
            u.get_full_name() or u.username,
            u.username,
            pwd,
            p.kelas_sekolah or '-',
            sabuk,
            jk,
            kat,
            hp_wali
        ])
        current_row2 = 4 + row_num2
        for c_idx in range(1, len(headers2) + 1):
            cell = ws2.cell(row=current_row2, column=c_idx)
            cell.border = THIN_BORDER
            if row_num2 % 2 == 0:
                cell.fill = ZEBRA_FILL
            if c_idx == 4:
                cell.font = Font(name='Calibri', size=10, bold=True)
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx == 5:
                cell.font = Font(name='Consolas', size=10, bold=True, color='8A1C14')
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx in [1, 2, 6, 7, 8]:
                cell.font = REGULAR_FONT
                cell.alignment = Alignment(horizontal='center', vertical='center')
            else:
                cell.font = REGULAR_FONT
                cell.alignment = Alignment(vertical='center')
        row_num2 += 1

    # SHEET 3: TIM PEMBINA & PELATIH
    ws3 = wb.create_sheet(title='Akun Pembina & Pelatih')
    ws3['A1'] = 'SILATTRACK - AKUN LOGIN PEMBINA & PELATIH ESKUL'
    ws3['A1'].font = TITLE_FONT
    ws3['A2'] = 'Akun Akses Kelola Sistem, Presensi, dan Sesi Latihan'
    ws3['A2'].font = SUBTITLE_FONT

    headers3 = ['No', 'Jabatan / Peran', 'Nama Lengkap', 'Username Login', 'Kata Sandi (Password)', 'No. WhatsApp', 'Status']
    ws3.append([])
    ws3.append(headers3)

    for col_idx, h in enumerate(headers3, 1):
        cell = ws3.cell(row=4, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    row_num3 = 1
    for u in User.objects.filter(role__in=['ADMIN', 'PELATIH']).order_by('role', 'username'):
        pwd = password_map.get(u.username, f"{u.username}123")
        ws3.append([
            row_num3,
            u.get_role_display(),
            u.get_full_name() or u.username,
            u.username,
            pwd,
            u.phone_number or '-',
            'Aktif' if u.is_active else 'Nonaktif'
        ])
        current_row3 = 4 + row_num3
        for c_idx in range(1, len(headers3) + 1):
            cell = ws3.cell(row=current_row3, column=c_idx)
            cell.border = THIN_BORDER
            if row_num3 % 2 == 0:
                cell.fill = ZEBRA_FILL
            if c_idx == 4:
                cell.font = Font(name='Calibri', size=10, bold=True)
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx == 5:
                cell.font = Font(name='Consolas', size=10, bold=True, color='8A1C14')
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx in [1, 2, 7]:
                cell.font = REGULAR_FONT
                cell.alignment = Alignment(horizontal='center', vertical='center')
            else:
                cell.font = REGULAR_FONT
                cell.alignment = Alignment(vertical='center')
        row_num3 += 1

    # Auto-adjust column width
    for sheet in [ws1, ws2, ws3]:
        sheet.row_dimensions[4].height = 26
        for col in sheet.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                val_str = str(cell.value or '')
                if cell.row < 4:
                    continue
                if len(val_str) > max_len:
                    max_len = len(val_str)
            sheet.column_dimensions[col_letter].width = max(max_len + 4, 12)

    filename = f"Data_Akun_SilatTrack_{timezone.now().strftime('%Y%m%d')}.xlsx"
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


