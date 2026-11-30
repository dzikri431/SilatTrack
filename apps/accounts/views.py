from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.utils import timezone

from .models import User, AccountRequest, PasswordResetToken
from apps.core.models import TingkatSabuk, KategoriTanding, Sekolah
from apps.members.models import AnggotaProfile, PelatihProfile
import re


def get_next_recommended_nis():
    """
    Menghitung rekomendasi NIS berikutnya untuk anggota baru.
    Mencari angka terbesar dengan pola 262701xx (dimulai dari 26270101).
    Jika belum ada, default mengembalikan 26270101.
    """
    max_nis = 26270100
    for m in AnggotaProfile.objects.all():
        nis_str = (m.nisn or '').strip()
        if re.match(r'^262701\d{2,}$', nis_str):
            try:
                val = int(nis_str)
                if val > max_nis:
                    max_nis = val
            except ValueError:
                pass
    return str(max_nis + 1)


# ─────────────────────────────────────────────────────────────
# HALAMAN PILIH LOGIN (landing)
# ─────────────────────────────────────────────────────────────

def login_select_view(request):
    """Halaman pilih peran sebelum login."""
    if request.user.is_authenticated:
        return redirect('core:dashboard')
    return render(request, 'accounts/login_select.html')


# ─────────────────────────────────────────────────────────────
# LOGIN TERPISAH PER PERAN
# ─────────────────────────────────────────────────────────────

def _do_login(request, expected_role, template_name, role_label):
    """Helper bersama untuk ketiga login view."""
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()

        user = authenticate(request, username=username, password=password)
        if user is not None:
            # Validasi peran
            if expected_role == 'ADMIN':
                if not user.is_admin_role:
                    messages.error(request, f"Akun ini bukan akun {role_label}.")
                    return render(request, template_name)
            elif user.role != expected_role:
                messages.error(request, f"Akun ini bukan akun {role_label}.")
                return render(request, template_name)
            is_first_login = (user.last_login is None)
            login(request, user)
            request.session['just_logged_in'] = True
            request.session['is_first_login'] = is_first_login
            
            user_display_name = user.get_full_name() or user.username
            if is_first_login:
                messages.success(request, f"Selamat Datang Pendekar {user_display_name} di SilatTrack!")
            else:
                messages.success(request, f"Selamat datang kembali, Pendekar {user_display_name}!")
            return redirect('core:dashboard')
        else:
            messages.error(request, "Username atau kata sandi yang kamu masukkan salah.")

    return render(request, template_name)


def login_view(request):
    """Login default — redirect ke halaman pilih peran."""
    return login_select_view(request)


def login_admin_view(request):
    return _do_login(request, 'ADMIN', 'accounts/login_admin.html', 'Admin / Pembina')


def login_pelatih_view(request):
    return _do_login(request, 'PELATIH', 'accounts/login_pelatih.html', 'Pelatih')


def login_anggota_view(request):
    return _do_login(request, 'ANGGOTA', 'accounts/login_anggota.html', 'Anggota')



def logout_view(request):
    logout(request)
    messages.info(request, "Kamu telah berhasil keluar dari sistem.")
    return redirect('accounts:login')


# ─────────────────────────────────────────────────────────────
# LUPA KATA SANDI — Minta token reset dari Admin
# ─────────────────────────────────────────────────────────────

def forgot_password_view(request):
    """
    Halaman lupa kata sandi: user memasukkan username mereka.
    Sistem menampilkan instruksi untuk menghubungi Admin agar
    Admin membuatkan token reset.
    """
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    role = request.GET.get('role', 'anggota')  # 'admin' | 'pelatih' | 'anggota'
    submitted = False
    found_user = None

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        role = request.POST.get('role', 'anggota')
        submitted = True
        found_user = User.objects.filter(username=username).first()
        # Selalu tampilkan pesan sukses (security: tidak bocorkan keberadaan akun)

    return render(request, 'accounts/forgot_password.html', {
        'role': role,
        'submitted': submitted,
        'found_user': found_user,
    })


def reset_password_view(request, token):
    """
    Halaman reset kata sandi menggunakan token yang diberikan Admin.
    """
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    reset_obj = PasswordResetToken.objects.filter(token=token).first()

    if not reset_obj or not reset_obj.is_valid:
        messages.error(request, "Link reset kata sandi tidak valid atau sudah kedaluwarsa. Minta token baru dari Admin.")
        return redirect('accounts:login')

    if request.method == 'POST':
        new_password = request.POST.get('new_password', '').strip()
        confirm_password = request.POST.get('confirm_password', '').strip()

        if len(new_password) < 6:
            messages.error(request, "Kata sandi minimal 6 karakter.")
            return render(request, 'accounts/reset_password.html', {'token': token, 'reset_obj': reset_obj})

        if new_password != confirm_password:
            messages.error(request, "Konfirmasi kata sandi tidak cocok.")
            return render(request, 'accounts/reset_password.html', {'token': token, 'reset_obj': reset_obj})

        user = reset_obj.user
        user.set_password(new_password)
        user.save()
        reset_obj.is_used = True
        reset_obj.save()

        messages.success(request, "Kata sandi berhasil direset! Silakan masuk dengan kata sandi baru.")
        # Redirect ke login sesuai role
        role = user.role
        if role == User.Role.ADMIN or user.is_superuser:
            return redirect('accounts:login_admin')
        elif role == User.Role.PELATIH:
            return redirect('accounts:login_pelatih')
        else:
            return redirect('accounts:login_anggota')

    return render(request, 'accounts/reset_password.html', {'token': token, 'reset_obj': reset_obj})


# ─────────────────────────────────────────────────────────────
# ADMIN: Kelola Token Reset Kata Sandi
# ─────────────────────────────────────────────────────────────

@login_required
def admin_reset_tokens_view(request):
    """Admin membuat dan melihat token reset kata sandi untuk user lain."""
    if not request.user.is_admin_role:
        messages.error(request, "Akses ditolak.")
        return redirect('core:dashboard')

    if request.method == 'POST':
        user_id = request.POST.get('user_id')
        target_user = User.objects.filter(id=user_id).first()
        if not target_user:
            messages.error(request, "Pengguna tidak ditemukan.")
            return redirect('accounts:admin_reset_tokens')

        # Nonaktifkan token lama yang belum dipakai
        PasswordResetToken.objects.filter(user=target_user, is_used=False).update(is_used=True)

        # Buat token baru
        new_token = PasswordResetToken(user=target_user, created_by=request.user)
        new_token.save()
        messages.success(
            request,
            f"Token reset berhasil dibuat untuk {target_user.get_full_name() or target_user.username}. "
            f"Bagikan link berikut: /auth/reset-password/{new_token.token}/"
        )
        return redirect('accounts:admin_reset_tokens')

    # Tampilkan semua token aktif dan semua user (kecuali admin yang login)
    tokens = PasswordResetToken.objects.select_related('user', 'created_by').order_by('-created_at')[:50]
    users = User.objects.exclude(id=request.user.id).order_by('role', 'first_name')
    return render(request, 'accounts/admin_reset_tokens.html', {
        'tokens': tokens,
        'users': users,
    })


def register_view(request):
    """
    Pendaftaran mandiri dinonaktifkan.
    Pembuatan akun pelatih dan anggota dipusatkan melalui Admin.
    """
    if request.user.is_authenticated and request.user.is_admin_role:
        return redirect('accounts:admin_create_user')

    messages.info(request, "Pendaftaran akun mandiri dinonaktifkan. Pembuatan akun pelatih dan anggota dilakukan langsung oleh Admin / Pembina eskul.")
    return redirect('accounts:login')


@login_required
def admin_create_user(request):
    """
    Pembuatan Akun:
    - Admin → langsung buat akun aktif
    - Pelatih → buat permohonan (AccountRequest) menunggu persetujuan Admin
    """
    if not request.user.is_admin_role and not request.user.is_pelatih_role:
        messages.error(request, "Akses ditolak.")
        return redirect('core:dashboard')

    sabuk_list = TingkatSabuk.objects.all().order_by('urutan_tingkat')
    kategori_list = KategoriTanding.objects.all().order_by('nama')
    sekolah_list = Sekolah.objects.filter(is_aktif=True).order_by('nama_sekolah')

    if request.method == 'POST':
        account_type = request.POST.get('account_type', 'ANGGOTA').upper()
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        password_confirm = request.POST.get('password_confirm', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        phone_number = request.POST.get('phone_number', '').strip()
        avatar = request.FILES.get('avatar')

        # Basic validations
        if not username or not password or not first_name:
            messages.error(request, "Username, Kata Sandi, dan Nama Depan wajib diisi.")
            return render(request, 'accounts/admin_create_user.html', {
                'sabuk_list': sabuk_list,
                'kategori_list': kategori_list,
                'sekolah_list': sekolah_list,
                'form_data': request.POST,
                'active_tab': account_type,
            })

        if password != password_confirm:
            messages.error(request, "Konfirmasi kata sandi tidak cocok. Silakan periksa kembali.")
            return render(request, 'accounts/admin_create_user.html', {
                'sabuk_list': sabuk_list,
                'kategori_list': kategori_list,
                'sekolah_list': sekolah_list,
                'form_data': request.POST,
                'active_tab': account_type,
            })

        if len(password) < 6:
            messages.error(request, "Kata sandi minimal harus terdiri dari 6 karakter.")
            return render(request, 'accounts/admin_create_user.html', {
                'sabuk_list': sabuk_list,
                'kategori_list': kategori_list,
                'sekolah_list': sekolah_list,
                'form_data': request.POST,
                'active_tab': account_type,
            })

        if User.objects.filter(username=username).exists():
            messages.error(request, f"Username '{username}' sudah digunakan. Silakan pilih username lain.")
            return render(request, 'accounts/admin_create_user.html', {
                'sabuk_list': sabuk_list,
                'kategori_list': kategori_list,
                'sekolah_list': sekolah_list,
                'form_data': request.POST,
                'active_tab': account_type,
            })


        # Process Pelatih Account Creation
        if account_type == 'PELATIH':
            nomor_registrasi = request.POST.get('nomor_registrasi', '').strip()
            tingkatan_pendekar = request.POST.get('tingkatan_pendekar', '').strip()
            spesialisasi = request.POST.get('spesialisasi', '').strip()
            sertifikasi_sk = request.POST.get('sertifikasi_sk', '').strip()

            if not nomor_registrasi:
                messages.error(request, "Nomor Registrasi / Lisensi Pelatih wajib diisi.")
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                })

            if PelatihProfile.objects.filter(nomor_registrasi=nomor_registrasi).exists():
                messages.error(request, f"Nomor Registrasi Pelatih '{nomor_registrasi}' sudah terdaftar.")
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                })

            try:
                with transaction.atomic():
                    new_user = User.objects.create_user(
                        username=username,
                        email=email,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        role=User.Role.PELATIH,
                        phone_number=phone_number,
                    )
                    if avatar:
                        new_user.avatar = avatar
                        new_user.save()

                    PelatihProfile.objects.create(
                        user=new_user,
                        nomor_registrasi=nomor_registrasi,
                        tingkatan_pendekar=tingkatan_pendekar,
                        spesialisasi=spesialisasi,
                        sertifikasi_sk=sertifikasi_sk,
                    )

                messages.success(request, f"Akun Pelatih '{new_user.get_full_name() or new_user.username}' (No. Reg: {nomor_registrasi}) berhasil dibuat!")
                return redirect('members:member_list')

            except Exception as e:
                messages.error(request, f"Terjadi kesalahan saat membuat akun pelatih: {str(e)}")
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                })

        # Process Anggota Account Creation
        else:
            nisn = request.POST.get('nisn', '').strip()
            sekolah_id = request.POST.get('sekolah_id')
            nama_sekolah_baru = request.POST.get('nama_sekolah_baru', '').strip()
            kelas_sekolah = request.POST.get('kelas_sekolah', '').strip()
            jenis_kelamin = request.POST.get('jenis_kelamin', AnggotaProfile.Gender.LAKI_LAKI)
            tanggal_lahir = request.POST.get('tanggal_lahir') or None
            sabuk_id = request.POST.get('sabuk_id')
            kategori_id = request.POST.get('kategori_id')
            nama_wali = request.POST.get('nama_wali', '').strip()
            no_hp_wali = request.POST.get('no_hp_wali', '').strip()
            status_keanggotaan = request.POST.get('status_keanggotaan', AnggotaProfile.MembershipStatus.AKTIF)

            if not nisn or not kelas_sekolah:
                messages.error(request, "NIS dan Kelas & Jurusan wajib diisi.")
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                })

            if len(nisn) < 4 or len(nisn) > 20:
                messages.error(
                    request,
                    "NIS harus terdiri dari 4 sampai 20 karakter alfanumerik (misal: 242510145)."
                )
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                })

            if AnggotaProfile.objects.filter(nisn=nisn).exists():
                messages.error(request, f"NIS '{nisn}' sudah terdaftar dalam sistem.")
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                })

            # Tentukan Sekolah
            sekolah_obj = None
            if nama_sekolah_baru:
                sekolah_obj, _ = Sekolah.objects.get_or_create(nama_sekolah=nama_sekolah_baru)
            elif sekolah_id:
                sekolah_obj = Sekolah.objects.filter(id=sekolah_id).first()
            if not sekolah_obj:
                sekolah_obj = Sekolah.objects.filter(is_aktif=True).first()

            try:
                with transaction.atomic():
                    new_user = User.objects.create_user(
                        username=username,
                        email=email,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        role=User.Role.ANGGOTA,
                        phone_number=phone_number,
                    )
                    if avatar:
                        new_user.avatar = avatar
                        new_user.save()

                    sabuk_obj = TingkatSabuk.objects.filter(id=sabuk_id).first() if sabuk_id else TingkatSabuk.objects.order_by('urutan_tingkat').first()
                    kategori_obj = KategoriTanding.objects.filter(id=kategori_id).first() if kategori_id else None

                    AnggotaProfile.objects.create(
                        user=new_user,
                        nisn=nisn,
                        sekolah=sekolah_obj,
                        jenis_kelamin=jenis_kelamin,
                        tanggal_lahir=tanggal_lahir,
                        kelas_sekolah=kelas_sekolah,
                        sabuk_saat_ini=sabuk_obj,
                        kategori_fokus=kategori_obj,
                        nama_wali=nama_wali,
                        no_hp_wali=no_hp_wali,
                        status_keanggotaan=status_keanggotaan,
                    )

                school_info = f" ({sekolah_obj.nama_sekolah})" if sekolah_obj else ""
                messages.success(request, f"Akun Anggota Pesilat '{new_user.get_full_name() or new_user.username}' (NIS: {nisn}){school_info} berhasil dibuat!")
                return redirect('members:member_list')

            except Exception as e:
                messages.error(request, f"Terjadi kesalahan saat membuat akun anggota: {str(e)}")
                return render(request, 'accounts/admin_create_user.html', {
                    'sabuk_list': sabuk_list,
                    'kategori_list': kategori_list,
                    'sekolah_list': sekolah_list,
                    'form_data': request.POST,
                    'active_tab': account_type,
                    'next_recommended_nis': get_next_recommended_nis(),
                })

    next_recommended_nis = get_next_recommended_nis()
    return render(request, 'accounts/admin_create_user.html', {
        'sabuk_list': sabuk_list,
        'kategori_list': kategori_list,
        'sekolah_list': sekolah_list,
        'active_tab': 'ANGGOTA',
        'next_recommended_nis': next_recommended_nis,
    })




@login_required
def profile_view(request):
    """
    Halaman manajemen profil pengguna:
    - Edit identitas pribadi (Nama, Username, Email, No HP, Foto Profil)
    - Edit profil spesifik eskul (Kelas, NISN, Keterangan Sabuk, Kategori, Kontak Wali)
    - Ubah Kata Sandi (Password Change)
    """
    user = request.user
    anggota_profile = getattr(user, 'anggota_profile', None)
    pelatih_profile = getattr(user, 'pelatih_profile', None)
    
    sabuk_list = TingkatSabuk.objects.all().order_by('urutan_tingkat')
    kategori_list = KategoriTanding.objects.all().order_by('nama')

    if request.method == 'POST':
        action = request.POST.get('action', 'update_profile')

        if action == 'update_profile':
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            username = request.POST.get('username', '').strip()
            email = request.POST.get('email', '').strip()
            phone_number = request.POST.get('phone_number', '').strip()
            avatar = request.FILES.get('avatar')

            if not username or not first_name:
                messages.error(request, "Nama Depan dan Username tidak boleh kosong.")
                return redirect('accounts:profile')

            # Periksa keunikan username jika diganti
            if username != user.username and User.objects.filter(username=username).exclude(id=user.id).exists():
                messages.error(request, f"Username '{username}' sudah digunakan oleh pengguna lain.")
                return redirect('accounts:profile')

            user.first_name = first_name
            user.last_name = last_name
            user.username = username
            user.email = email
            user.phone_number = phone_number
            if avatar:
                user.avatar = avatar
            user.save()

            # Update spesifik Anggota
            if anggota_profile:
                kelas_sekolah = request.POST.get('kelas_sekolah', '').strip()
                nisn = request.POST.get('nisn', '').strip()
                jenis_kelamin = request.POST.get('jenis_kelamin', anggota_profile.jenis_kelamin)
                nama_wali = request.POST.get('nama_wali', '').strip()
                no_hp_wali = request.POST.get('no_hp_wali', '').strip()
                sabuk_id = request.POST.get('sabuk_id')
                kategori_id = request.POST.get('kategori_id')

                if nisn and nisn != anggota_profile.nisn and AnggotaProfile.objects.filter(nisn=nisn).exclude(user_id=user.id).exists():
                    messages.error(request, f"NIS '{nisn}' sudah terdaftar untuk siswa lain.")
                    return redirect('accounts:profile')

                if nisn:
                    anggota_profile.nisn = nisn
                if kelas_sekolah:
                    anggota_profile.kelas_sekolah = kelas_sekolah
                anggota_profile.jenis_kelamin = jenis_kelamin
                anggota_profile.nama_wali = nama_wali
                anggota_profile.no_hp_wali = no_hp_wali

                if sabuk_id:
                    anggota_profile.sabuk_saat_ini = TingkatSabuk.objects.filter(id=sabuk_id).first()
                if kategori_id:
                    anggota_profile.kategori_fokus = KategoriTanding.objects.filter(id=kategori_id).first()
                elif kategori_id == '':
                    anggota_profile.kategori_fokus = None

                anggota_profile.save()

            # Update spesifik Pelatih
            elif pelatih_profile:
                pelatih_profile.tingkatan_pendekar = request.POST.get('tingkatan_pendekar', '').strip()
                pelatih_profile.spesialisasi = request.POST.get('spesialisasi', '').strip()
                pelatih_profile.sertifikasi_sk = request.POST.get('sertifikasi_sk', '').strip()
                pelatih_profile.save()

            messages.success(request, "Profil berhasil diperbarui!")
            return redirect('accounts:profile')

        elif action == 'change_password':
            current_password = request.POST.get('current_password', '').strip()
            new_password = request.POST.get('new_password', '').strip()
            confirm_new_password = request.POST.get('confirm_new_password', '').strip()

            if not user.check_password(current_password):
                messages.error(request, "Kata sandi saat ini yang kamu masukkan salah.")
                return redirect('accounts:profile')

            if new_password != confirm_new_password:
                messages.error(request, "Kata sandi baru dan konfirmasi tidak cocok.")
                return redirect('accounts:profile')

            if len(new_password) < 6:
                messages.error(request, "Kata sandi baru minimal harus 6 karakter.")
                return redirect('accounts:profile')

            user.set_password(new_password)
            user.save()
            update_session_auth_hash(request, user)  # Pertahankan sesi login
            messages.success(request, "Kata sandi berhasil diperbarui dengan aman!")
            return redirect('accounts:profile')

    context = {
        'user': user,
        'anggota_profile': anggota_profile,
        'pelatih_profile': pelatih_profile,
        'sabuk_list': sabuk_list,
        'kategori_list': kategori_list,
    }
    return render(request, 'accounts/profile.html', context)


# ─────────────────────────────────────────────────────────────
# PELATIH: Ajukan Permohonan Pembuatan Akun
# ─────────────────────────────────────────────────────────────

@login_required
def pelatih_request_account(request):
    """
    Pelatih mengajukan permohonan pembuatan akun Anggota (atau Pelatih lain).
    Permohonan harus disetujui Admin sebelum akun dibuat.
    """
    from .models import AccountRequest

    if not request.user.is_pelatih_role:
        messages.error(request, "Akses ditolak.")
        return redirect('core:dashboard')

    sabuk_list    = TingkatSabuk.objects.all().order_by('urutan_tingkat')
    kategori_list = KategoriTanding.objects.all().order_by('nama')
    sekolah_list  = Sekolah.objects.filter(is_aktif=True).order_by('nama_sekolah')

    if request.method == 'POST':
        account_type     = request.POST.get('account_type', 'ANGGOTA').upper()
        username         = request.POST.get('username', '').strip()
        password         = request.POST.get('password', '').strip()
        password_confirm = request.POST.get('password_confirm', '').strip()
        first_name       = request.POST.get('first_name', '').strip()
        last_name        = request.POST.get('last_name', '').strip()
        email            = request.POST.get('email', '').strip()
        phone_number     = request.POST.get('phone_number', '').strip()

        ctx = {
            'sabuk_list': sabuk_list, 'kategori_list': kategori_list,
            'sekolah_list': sekolah_list, 'form_data': request.POST,
            'active_tab': account_type,
            'next_recommended_nis': get_next_recommended_nis(),
        }

        # Validasi dasar
        if not username or not password or not first_name:
            messages.error(request, "Username, Kata Sandi, dan Nama Depan wajib diisi.")
            return render(request, 'accounts/pelatih_request_account.html', ctx)

        if password != password_confirm:
            messages.error(request, "Konfirmasi kata sandi tidak cocok.")
            return render(request, 'accounts/pelatih_request_account.html', ctx)

        if len(password) < 6:
            messages.error(request, "Kata sandi minimal 6 karakter.")
            return render(request, 'accounts/pelatih_request_account.html', ctx)

        if User.objects.filter(username=username).exists():
            messages.error(request, f"Username '{username}' sudah digunakan.")
            return render(request, 'accounts/pelatih_request_account.html', ctx)

        if AccountRequest.objects.filter(username=username, status=AccountRequest.Status.PENDING).exists():
            messages.error(request, f"Sudah ada permohonan pending untuk username '{username}'.")
            return render(request, 'accounts/pelatih_request_account.html', ctx)

        # Kumpulkan extra_data sesuai tipe akun
        extra = {}
        if account_type == 'PELATIH':
            nomor_registrasi = request.POST.get('nomor_registrasi', '').strip()
            if not nomor_registrasi:
                messages.error(request, "Nomor Registrasi / Lisensi Pelatih wajib diisi.")
                return render(request, 'accounts/pelatih_request_account.html', ctx)
            extra = {
                'nomor_registrasi':  nomor_registrasi,
                'tingkatan_pendekar': request.POST.get('tingkatan_pendekar', '').strip(),
                'spesialisasi':       request.POST.get('spesialisasi', '').strip(),
                'sertifikasi_sk':     request.POST.get('sertifikasi_sk', '').strip(),
            }
        else:
            nisn         = request.POST.get('nisn', '').strip()
            kelas_sekolah = request.POST.get('kelas_sekolah', '').strip()
            if not nisn or not kelas_sekolah:
                messages.error(request, "NIS dan Kelas wajib diisi.")
                return render(request, 'accounts/pelatih_request_account.html', ctx)
            if len(nisn) < 4 or len(nisn) > 20:
                messages.error(request, "NIS harus terdiri dari 4 sampai 20 karakter alfanumerik (misal: 242510145).")
                return render(request, 'accounts/pelatih_request_account.html', ctx)
            if AnggotaProfile.objects.filter(nisn=nisn).exists():
                messages.error(request, f"NIS '{nisn}' sudah terdaftar.")
                return render(request, 'accounts/pelatih_request_account.html', ctx)
            extra = {
                'nisn':          nisn,
                'kelas_sekolah': kelas_sekolah,
                'jenis_kelamin': request.POST.get('jenis_kelamin', 'L'),
                'tanggal_lahir': request.POST.get('tanggal_lahir', ''),
                'sekolah_id':    request.POST.get('sekolah_id', ''),
                'nama_sekolah_baru': request.POST.get('nama_sekolah_baru', '').strip(),
                'sabuk_id':      request.POST.get('sabuk_id', ''),
                'kategori_id':   request.POST.get('kategori_id', ''),
                'nama_wali':     request.POST.get('nama_wali', '').strip(),
                'no_hp_wali':    request.POST.get('no_hp_wali', '').strip(),
            }

        # Simpan password terenkripsi
        temp_user = User()
        temp_user.set_password(password)
        hashed = temp_user.password

        AccountRequest.objects.create(
            requested_by  = request.user,
            account_type  = account_type,
            username      = username,
            first_name    = first_name,
            last_name     = last_name,
            email         = email,
            phone_number  = phone_number,
            password_hash = hashed,
            extra_data    = extra,
        )

        messages.success(request,
            f"Permohonan akun untuk '{first_name} {last_name}' berhasil dikirim dan menunggu persetujuan Admin.")
        return redirect('accounts:my_account_requests')

    return render(request, 'accounts/pelatih_request_account.html', {
        'sabuk_list':    sabuk_list,
        'kategori_list': kategori_list,
        'sekolah_list':  sekolah_list,
        'active_tab':    'ANGGOTA',
        'next_recommended_nis': get_next_recommended_nis(),
    })


@login_required
def my_account_requests(request):
    """Pelatih melihat riwayat permohonan akun yang dia ajukan."""
    from .models import AccountRequest
    if not request.user.is_pelatih_role:
        return redirect('core:dashboard')
    requests_list = AccountRequest.objects.filter(requested_by=request.user).order_by('-created_at')
    return render(request, 'accounts/my_account_requests.html', {'requests_list': requests_list})


# ─────────────────────────────────────────────────────────────
# ADMIN: Kelola Permohonan Akun dari Pelatih
# ─────────────────────────────────────────────────────────────

@login_required
def admin_account_requests(request):
    """Admin melihat semua permohonan akun yang masuk dari Pelatih."""
    from .models import AccountRequest
    if not request.user.is_admin_role:
        messages.error(request, "Akses ditolak.")
        return redirect('core:dashboard')

    status_filter = request.GET.get('status', 'PENDING')
    qs = AccountRequest.objects.select_related('requested_by', 'reviewed_by')
    if status_filter in ('PENDING', 'APPROVED', 'REJECTED'):
        qs = qs.filter(status=status_filter)

    pending_count = AccountRequest.objects.filter(status=AccountRequest.Status.PENDING).count()
    return render(request, 'accounts/admin_account_requests.html', {
        'requests_list':  qs,
        'status_filter':  status_filter,
        'pending_count':  pending_count,
        'statuses': [
            ('PENDING',  'Menunggu'),
            ('APPROVED', 'Disetujui'),
            ('REJECTED', 'Ditolak'),
        ],
    })


@login_required
def admin_review_request(request, request_id):
    """Admin menyetujui atau menolak satu permohonan akun."""
    from .models import AccountRequest

    if not request.user.is_admin_role:
        messages.error(request, "Akses ditolak.")
        return redirect('core:dashboard')

    acc_req = get_object_or_404(AccountRequest, id=request_id, status=AccountRequest.Status.PENDING)

    if request.method == 'POST':
        action        = request.POST.get('action')          # 'approve' | 'reject'
        catatan_admin = request.POST.get('catatan_admin', '').strip()

        if action == 'reject':
            acc_req.status        = AccountRequest.Status.REJECTED
            acc_req.catatan_admin = catatan_admin
            acc_req.reviewed_by   = request.user
            acc_req.reviewed_at   = timezone.now()
            acc_req.save()
            messages.warning(request, f"Permohonan akun '{acc_req.first_name} {acc_req.last_name}' ditolak.")
            return redirect('accounts:admin_account_requests')

        if action == 'approve':
            # Cek duplikat username lagi (mungkin sudah dibuat saat pending)
            if User.objects.filter(username=acc_req.username).exists():
                messages.error(request, f"Username '{acc_req.username}' sudah ada. Tolak permohonan ini.")
                return redirect('accounts:admin_account_requests')

            try:
                with transaction.atomic():
                    extra = acc_req.extra_data

                    new_user = User(
                        username     = acc_req.username,
                        email        = acc_req.email,
                        first_name   = acc_req.first_name,
                        last_name    = acc_req.last_name,
                        role         = acc_req.account_type,
                        phone_number = acc_req.phone_number,
                        password     = acc_req.password_hash,  # sudah terenkripsi
                    )
                    new_user.save()

                    if acc_req.account_type == 'PELATIH':
                        PelatihProfile.objects.create(
                            user                = new_user,
                            nomor_registrasi    = extra.get('nomor_registrasi', ''),
                            tingkatan_pendekar  = extra.get('tingkatan_pendekar', ''),
                            spesialisasi        = extra.get('spesialisasi', ''),
                            sertifikasi_sk      = extra.get('sertifikasi_sk', ''),
                        )
                    else:
                        # Tentukan sekolah
                        sekolah_obj = None
                        nama_baru = extra.get('nama_sekolah_baru', '')
                        sekolah_id = extra.get('sekolah_id', '')
                        if nama_baru:
                            sekolah_obj, _ = Sekolah.objects.get_or_create(nama_sekolah=nama_baru)
                        elif sekolah_id:
                            sekolah_obj = Sekolah.objects.filter(id=sekolah_id).first()
                        if not sekolah_obj:
                            sekolah_obj = Sekolah.objects.filter(is_aktif=True).first()

                        sabuk_obj    = TingkatSabuk.objects.filter(id=extra.get('sabuk_id')).first() if extra.get('sabuk_id') else TingkatSabuk.objects.order_by('urutan_tingkat').first()
                        kategori_obj = KategoriTanding.objects.filter(id=extra.get('kategori_id')).first() if extra.get('kategori_id') else None

                        AnggotaProfile.objects.create(
                            user                = new_user,
                            nisn                = extra.get('nisn', ''),
                            sekolah             = sekolah_obj,
                            jenis_kelamin       = extra.get('jenis_kelamin', 'L'),
                            tanggal_lahir       = extra.get('tanggal_lahir') or None,
                            kelas_sekolah       = extra.get('kelas_sekolah', ''),
                            sabuk_saat_ini      = sabuk_obj,
                            kategori_fokus      = kategori_obj,
                            nama_wali           = extra.get('nama_wali', ''),
                            no_hp_wali          = extra.get('no_hp_wali', ''),
                            status_keanggotaan  = AnggotaProfile.MembershipStatus.AKTIF,
                        )

                    acc_req.status        = AccountRequest.Status.APPROVED
                    acc_req.catatan_admin = catatan_admin
                    acc_req.reviewed_by   = request.user
                    acc_req.reviewed_at   = timezone.now()
                    acc_req.save()

                messages.success(request,
                    f"Akun '{new_user.get_full_name() or new_user.username}' berhasil dibuat dan disetujui!")
                return redirect('accounts:admin_account_requests')

            except Exception as e:
                messages.error(request, f"Gagal membuat akun: {str(e)}")
                return redirect('accounts:admin_account_requests')

    return render(request, 'accounts/admin_review_request.html', {'acc_req': acc_req})
