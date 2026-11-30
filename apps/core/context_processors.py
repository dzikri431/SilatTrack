from apps.core.models import Perguruan


def perguruan_context(request):
    """
    Context processor global untuk menyediakan data identitas dan logo perguruan silat
    ke seluruh template aplikasi (Header, Navigasi, Login, Sertifikat, KTA, dan Laporan).
    Juga mendeteksi popup selamat datang bagi user yang baru saja login.
    """
    try:
        perguruan = Perguruan.get_solo()
    except Exception:
        perguruan = None

    just_logged_in = False
    is_first_login = False
    if hasattr(request, 'session'):
        if request.session.get('just_logged_in'):
            just_logged_in = True
            is_first_login = request.session.get('is_first_login', False)
            # Bersihkan session flag agar popup selamat datang hanya muncul 1 kali tepat setelah login
            request.session.pop('just_logged_in', None)
            request.session.pop('is_first_login', None)

    return {
        'perguruan_info': perguruan,
        'just_logged_in': just_logged_in,
        'is_first_login': is_first_login,
    }
