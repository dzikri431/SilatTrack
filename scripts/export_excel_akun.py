import os
import sys
import django
from datetime import datetime

# Tambahkan root path project ke sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'silattrack.settings')
django.setup()

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from apps.accounts.models import User
from apps.members.models import AnggotaProfile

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

# ─────────────────────────────────────────────────────────────
# SHEET 1: SEMUA AKUN PENGGUNA
# ─────────────────────────────────────────────────────────────
ws1 = wb.active
ws1.title = 'Semua Akun Pengguna'

ws1['A1'] = 'SILATTRACK - DAFTAR AKUN PENGGUNA SISTEM'
ws1['A1'].font = TITLE_FONT
ws1['A2'] = f'Waktu Ekspor: {datetime.now().strftime("%d-%m-%Y %H:%M")} | Ekstrakurikuler Pencak Silat SMK Antartika 1'
ws1['A2'].font = SUBTITLE_FONT

headers1 = ['No', 'Username', 'Nama Lengkap', 'Peran (Role)', 'NIS / No. Induk', 'Kelas', 'Tingkat Sabuk', 'No. HP / WhatsApp', 'Status Akun']
ws1.append([])
ws1.append(headers1)

header_row1 = 4
for col_idx, h in enumerate(headers1, 1):
    cell = ws1.cell(row=header_row1, column=col_idx)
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
    status = 'Aktif' if u.is_active else 'Nonaktif'
    
    current_row = header_row1 + row_num
    ws1.append([
        row_num,
        u.username,
        u.get_full_name() or u.username,
        u.get_role_display(),
        nis,
        kelas,
        sabuk,
        hp,
        status
    ])
    
    for c_idx in range(1, len(headers1) + 1):
        cell = ws1.cell(row=current_row, column=c_idx)
        cell.font = REGULAR_FONT
        cell.border = THIN_BORDER
        if row_num % 2 == 0:
            cell.fill = ZEBRA_FILL
        if c_idx in [1, 5, 6, 7, 9]:
            cell.alignment = Alignment(horizontal='center', vertical='center')
        else:
            cell.alignment = Alignment(vertical='center')
    row_num += 1

# ─────────────────────────────────────────────────────────────
# SHEET 2: KHUSUS ANGGOTA (SISWA PESILAT BERURUT SESUAI NIS)
# ─────────────────────────────────────────────────────────────
ws2 = wb.create_sheet(title='Data Anggota Pesilat')

ws2['A1'] = 'SILATTRACK - DATA ANGGOTA & SISWA PESILAT'
ws2['A1'].font = TITLE_FONT
ws2['A2'] = f'Total Anggota: {AnggotaProfile.objects.count()} Pesilat | Terurut Berdasarkan NIS'
ws2['A2'].font = SUBTITLE_FONT

headers2 = ['No', 'NIS', 'Nama Lengkap', 'Username', 'Kelas', 'Tingkat Sabuk', 'Jenis Kelamin', 'Kategori Fokus', 'No. HP / Kontak Wali', 'Status Keanggotaan']
ws2.append([])
ws2.append(headers2)

header_row2 = 4
for col_idx, h in enumerate(headers2, 1):
    cell = ws2.cell(row=header_row2, column=col_idx)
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
    
    current_row = header_row2 + row_num2
    ws2.append([
        row_num2,
        p.nisn or '-',
        u.get_full_name() or u.username,
        u.username,
        p.kelas_sekolah or '-',
        sabuk,
        jk,
        kat,
        hp_wali,
        p.get_status_keanggotaan_display()
    ])
    
    for c_idx in range(1, len(headers2) + 1):
        cell = ws2.cell(row=current_row, column=c_idx)
        cell.font = REGULAR_FONT
        cell.border = THIN_BORDER
        if row_num2 % 2 == 0:
            cell.fill = ZEBRA_FILL
        if c_idx in [1, 2, 5, 6, 7, 10]:
            cell.alignment = Alignment(horizontal='center', vertical='center')
        else:
            cell.alignment = Alignment(vertical='center')
    row_num2 += 1

# ─────────────────────────────────────────────────────────────
# SHEET 3: TIM PEMBINA & PELATIH
# ─────────────────────────────────────────────────────────────
ws3 = wb.create_sheet(title='Pembina & Pelatih')

ws3['A1'] = 'SILATTRACK - TIM PEMBINA & PELATIH ESKUL'
ws3['A1'].font = TITLE_FONT
ws3['A2'] = 'Akun Pembina, Pelatih Kepala, dan Asisten Pelatih (ASPEL)'
ws3['A2'].font = SUBTITLE_FONT

headers3 = ['No', 'Username', 'Nama Lengkap', 'Jabatan / Peran', 'No. WhatsApp', 'Status Akun']
ws3.append([])
ws3.append(headers3)

header_row3 = 4
for col_idx, h in enumerate(headers3, 1):
    cell = ws3.cell(row=header_row3, column=col_idx)
    cell.fill = HEADER_FILL
    cell.font = HEADER_FONT
    cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

row_num3 = 1
for u in User.objects.filter(role__in=['ADMIN', 'PELATIH']).order_by('role', 'username'):
    current_row = header_row3 + row_num3
    ws3.append([
        row_num3,
        u.username,
        u.get_full_name() or u.username,
        u.get_role_display(),
        u.phone_number or '-',
        'Aktif' if u.is_active else 'Nonaktif'
    ])
    for c_idx in range(1, len(headers3) + 1):
        cell = ws3.cell(row=current_row, column=c_idx)
        cell.font = REGULAR_FONT
        cell.border = THIN_BORDER
        if row_num3 % 2 == 0:
            cell.fill = ZEBRA_FILL
        if c_idx in [1, 5, 6]:
            cell.alignment = Alignment(horizontal='center', vertical='center')
        else:
            cell.alignment = Alignment(vertical='center')
    row_num3 += 1

# Auto-adjust column widths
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

os.makedirs('docs', exist_ok=True)
output_path = 'docs/Data_Akun_Pengguna_SilatTrack.xlsx'
wb.save(output_path)
print(f'BERHASIL: File tersimpan di {output_path}')
