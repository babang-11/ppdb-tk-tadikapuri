import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, make_response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
import time
import random
import json
import urllib.request
import urllib.error
import ssl
from io import BytesIO
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ================= MUAT KONFIGURASI .ENV =================
env_path = os.path.join(BASE_DIR, '.env')
if os.path.exists(env_path):
    with open(env_path) as f:
        for line in f:
            if '=' in line and not line.strip().startswith('#'):
                k, v = line.strip().split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, 'templates'),
    static_folder=os.path.join(BASE_DIR, 'static')
)
IS_PRODUCTION = 'PYTHONANYWHERE_DOMAIN' in os.environ
app.config.update(
    SESSION_COOKIE_SECURE=IS_PRODUCTION,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
)

# ================= SECRET KEY =================
app.secret_key = os.environ.get('SECRET_KEY') or os.urandom(24).hex()

@app.before_request
def lindungi_file_sensitif():
    path = request.path
    if path.startswith('/static/uploads/') or path.startswith('/static/bukti/'):
        if 'login' not in session:
            return "Akses ditolak!", 403
        if session.get('role') == 'admin':
            return None

        nama_file = os.path.basename(path)
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM users WHERE email=? AND foto=?",
            (session['email'], nama_file)
        )
        milik_profil = cur.fetchone()
        cur.execute(
            "SELECT 1 FROM siswa WHERE email=? AND (file_kk=? OR file_akta=? OR foto=?)",
            (session['email'], nama_file, nama_file, nama_file)
        )
        milik_siswa = cur.fetchone()
        cur.execute(
            "SELECT 1 FROM pembayaran WHERE email=? AND bukti=?",
            (session['email'], nama_file)
        )
        milik_bayar = cur.fetchone()
        cur.execute(
            "SELECT 1 FROM pembayaran_spp WHERE email=? AND bukti=?",
            (session['email'], nama_file)
        )
        milik_spp = cur.fetchone()
        conn.close()

        if not (milik_profil or milik_siswa or milik_bayar or milik_spp):
            return "Akses ditolak!", 403

@app.after_request
def set_security_headers(response):
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'geolocation=(), microphone=(), camera=()'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: blob:; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        "frame-ancestors 'none';"
    )
    return response

# ================= KONFIGURASI BREVO OTP =================
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '').strip()
BREVO_SENDER_EMAIL = os.environ.get('BREVO_SENDER_EMAIL', 'bangbabank1@gmail.com').strip()
BREVO_SENDER_NAME = 'PPDB TK Tadika Puri'

def kirim_email_otp(email_tujuan, nama_penerima, kode_otp, tujuan):
    if not BREVO_API_KEY:
        print(f"[DEBUG OTP] Tujuan: {email_tujuan} | Kode OTP: {kode_otp}")
        return False, "API Key Brevo belum diatur di file .env."

    judul = (
        f"{kode_otp} - Kode Verifikasi Pendaftaran PPDB TK Tadika Puri"
        if tujuan == 'register'
        else f"{kode_otp} - Kode Reset Password PPDB TK Tadika Puri"
    )
    keterangan = (
        "verifikasi pendaftaran akun orang tua"
        if tujuan == 'register'
        else "mengatur ulang kata sandi akun PPDB Anda"
    )

    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 14px; background-color: #ffffff;">
        <h2 style="color: #0284c7; margin-bottom: 8px;">PPDB TK Tadika Puri</h2>
        <p style="color: #334155; font-size: 14px;">Halo <strong>{nama_penerima}</strong>,</p>
        <p style="color: #475569; font-size: 14px; line-height: 1.5;">
            Gunakan kode OTP 6 digit di bawah ini untuk {keterangan}:
        </p>
        <div style="margin: 22px 0; padding: 16px; background-color: #f0f9ff; border: 1px dashed #0284c7; border-radius: 12px; text-align: center;">
            <span style="font-size: 30px; font-weight: bold; letter-spacing: 8px; color: #0369a1;">{kode_otp}</span>
        </div>
        <p style="color: #64748b; font-size: 12.5px;">
            Kode ini hanya berlaku selama <strong>5 menit</strong>. Jangan berikan kode ini kepada siapa pun.
        </p>
    </div>
    """

    payload = {
        "sender": {"name": BREVO_SENDER_NAME, "email": BREVO_SENDER_EMAIL},
        "to": [{"email": email_tujuan, "name": nama_penerima}],
        "subject": judul,
        "htmlContent": html_content
    }

    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": BREVO_API_KEY,
            "content-type": "application/json",
            "user-agent": "PPDB-Tadika-Puri/1.0"
        },
        method="POST"
    )

    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=20, context=ctx) as res:
            if res.status in (200, 201, 202):
                return True, "OK"
            return False, f"Gagal mengirim email (Status {res.status})."
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")
        print(f"Brevo HTTP {e.code}: {detail}")
        return False, f"Server email menolak ({e.code}). Pastikan API Key aktif & Sender Verified."
    except Exception as e:
        print("Error koneksi Brevo:", repr(e))
        return False, "Gagal terhubung ke server email. Silakan coba beberapa saat lagi."

# ================= KONFIGURASI SQLITE DATABASE =================
DB_PATH = os.path.join(BASE_DIR, 'ppdb.db')

UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static/uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def hitung_biaya_ppdb(jenjang, tipe_program, kelas):
    tarif_dasar = {
        ('Pre-Kinder', 'Tatap Muka Rutin'): 1500000,
        ('Pre-Kinder', 'Daring Rutin'): 1000000,
        ('Kinder A', 'Tatap Muka Rutin'): 1750000,
        ('Kinder A', 'Daring Rutin'): 1200000,
        ('Kinder B', 'Tatap Muka Rutin'): 2000000,
        ('Kinder B', 'Daring Rutin'): 1350000,
    }
    biaya_program = tarif_dasar.get((jenjang, tipe_program), 1750000)
    biaya_kelas = 500000 if kelas == 'Inklusi' else 0
    total = biaya_program + biaya_kelas
    return {
        'biaya_program': biaya_program,
        'biaya_kelas': biaya_kelas,
        'total': total
    }

def hitung_spp_bulanan(jenjang, tipe_program, kelas):
    tarif_spp = {
        ('Pre-Kinder', 'Tatap Muka Rutin'): 350000,
        ('Pre-Kinder', 'Daring Rutin'): 250000,
        ('Kinder A', 'Tatap Muka Rutin'): 400000,
        ('Kinder A', 'Daring Rutin'): 300000,
        ('Kinder B', 'Tatap Muka Rutin'): 450000,
        ('Kinder B', 'Daring Rutin'): 325000,
    }
    spp_dasar = tarif_spp.get((jenjang, tipe_program), 400000)
    tambahan_inklusi = 150000 if kelas == 'Inklusi' else 0
    total = spp_dasar + tambahan_inklusi
    return {
        'spp_dasar': spp_dasar,
        'tambahan_inklusi': tambahan_inklusi,
        'total': total
    }

def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            foto TEXT,
            no_hp TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS siswa (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            nama_siswa TEXT,
            nama_panggilan TEXT,
            tempat_lahir TEXT,
            tanggal_lahir TEXT,
            jenis_kelamin TEXT,
            agama TEXT,
            alamat TEXT,
            tinggi_badan TEXT,
            berat_badan TEXT,
            nama_ayah TEXT,
            pekerjaan_ayah TEXT,
            nama_ibu TEXT,
            pekerjaan_ibu TEXT,
            jenjang TEXT DEFAULT 'Kinder A',
            tipe_program TEXT DEFAULT 'Tatap Muka Rutin',
            kelas TEXT DEFAULT 'Reguler',
            file_kk TEXT,
            file_akta TEXT,
            foto TEXT,
            status TEXT DEFAULT 'Belum Verifikasi'
        )
    """)

    kolom_siswa = [row[1] for row in cur.execute("PRAGMA table_info(siswa)").fetchall()]
    if 'email' not in kolom_siswa:
        cur.execute("ALTER TABLE siswa ADD COLUMN email TEXT")
    if 'jenjang' not in kolom_siswa:
        cur.execute("ALTER TABLE siswa ADD COLUMN jenjang TEXT DEFAULT 'Kinder A'")
    if 'tipe_program' not in kolom_siswa:
        cur.execute("ALTER TABLE siswa ADD COLUMN tipe_program TEXT DEFAULT 'Tatap Muka Rutin'")
    if 'kelas' not in kolom_siswa:
        cur.execute("ALTER TABLE siswa ADD COLUMN kelas TEXT DEFAULT 'Reguler'")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS pembayaran (
            id_pembayaran INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            metode_pembayaran TEXT DEFAULT 'Bank BCA',
            nominal INTEGER DEFAULT 0,
            bukti TEXT,
            status TEXT DEFAULT 'Menunggu Verifikasi'
        )
    """)

    kolom_bayar = [row[1] for row in cur.execute("PRAGMA table_info(pembayaran)").fetchall()]
    if 'metode_pembayaran' not in kolom_bayar:
        cur.execute("ALTER TABLE pembayaran ADD COLUMN metode_pembayaran TEXT DEFAULT 'Bank BCA'")
    if 'nominal' not in kolom_bayar:
        cur.execute("ALTER TABLE pembayaran ADD COLUMN nominal INTEGER DEFAULT 0")

    # Tabel Pembayaran SPP Bulanan
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pembayaran_spp (
            id_spp INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            nama_siswa TEXT,
            bulan TEXT,
            nominal INTEGER DEFAULT 0,
            metode_pembayaran TEXT DEFAULT 'Bank BCA',
            bukti TEXT,
            status TEXT DEFAULT 'Menunggu Verifikasi',
            tanggal_upload TEXT
        )
    """)

    cur.execute("SELECT id, password FROM users WHERE role='admin'")
    admin_user = cur.fetchone()
    if not admin_user:
        cur.execute(
            "INSERT INTO users (nama, email, password, role) VALUES (?, ?, ?, ?)",
            ('Admin TK Tadika Puri', 'admin@tadikapuri.com', generate_password_hash('admin123'), 'admin')
        )
    elif admin_user['password'] == 'admin123':
        cur.execute(
            "UPDATE users SET password=? WHERE id=?",
            (generate_password_hash('admin123'), admin_user['id'])
        )

    conn.commit()
    conn.close()

init_db()

def buat_captcha_mtk():
    angka1 = random.randint(1, 20)
    angka2 = random.randint(1, 20)
    soal = f"{angka1} + {angka2} = ?"
    session['captcha_jawaban'] = angka1 + angka2
    session['captcha_soal'] = soal
    return soal

@app.route('/refresh_captcha')
def refresh_captcha():
    return jsonify({'soal': buat_captcha_mtk()})

@app.route('/')
def home():
    sudah_bayar = False
    if 'login' in session:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT *
            FROM pembayaran
            WHERE email=?
            ORDER BY id_pembayaran DESC
            LIMIT 1
        """, (session['email'],))
        bayar = cur.fetchone()
        conn.close()
        if bayar:
            sudah_bayar = True

    return render_template('landing.html', sudah_bayar=sudah_bayar)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        jawaban_user = request.form.get('captcha', '').strip()

        sekarang = int(time.time())
        lock_until = session.get('login_lock_until', 0)
        if sekarang < lock_until:
            sisa = lock_until - sekarang
            flash(f"Terlalu banyak percobaan gagal. Silakan tunggu {sisa} detik lagi.")
            return render_template('login.html', captcha_soal=buat_captcha_mtk(), email_lama=email)

        jawaban_benar = session.pop('captcha_jawaban', None)
        if jawaban_benar is None or not jawaban_user.isdigit() or int(jawaban_user) != jawaban_benar:
            gagal = session.get('login_gagal', 0) + 1
            session['login_gagal'] = gagal
            if gagal >= 5:
                session['login_lock_until'] = sekarang + 60
                session['login_gagal'] = 0
                flash("Terlalu banyak percobaan salah. Akun dikunci sementara selama 60 detik.")
            else:
                flash("Kode keamanan (hasil penjumlahan) salah! Silakan hitung kembali.")
            return render_template('login.html', captcha_soal=buat_captcha_mtk(), email_lama=email)

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT nama, email, password, role, foto FROM users WHERE LOWER(email)=LOWER(?)", (email,))
        user = cur.fetchone()
        conn.close()

        is_valid = False
        if user:
            if user[2] == password or check_password_hash(user[2], password):
                is_valid = True

        if is_valid:
            session.pop('login_gagal', None)
            session.pop('login_lock_until', None)
            session['login'] = True
            session['nama'] = user[0]
            session['email'] = user[1]
            session['role'] = user[3]
            if user[4]:
                session['foto'] = user[4]

            if user[3] == 'admin':
                return redirect('/admin_dashboard')
            else:
                return redirect('/dashboard')

        gagal = session.get('login_gagal', 0) + 1
        session['login_gagal'] = gagal
        if gagal >= 5:
            session['login_lock_until'] = sekarang + 60
            session['login_gagal'] = 0
            flash("Terlalu banyak percobaan salah. Coba lagi dalam 60 detik.")
        else:
            flash("Login gagal! Email atau password salah.")

        return render_template('login.html', captcha_soal=buat_captcha_mtk(), email_lama=email)

    return render_template('login.html', captcha_soal=buat_captcha_mtk())

@app.route('/dashboard')
def dashboard():
    if 'login' not in session:
        return redirect('/login')

    if session.get('role') == 'admin':
        return redirect('/admin_dashboard')

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT status, metode_pembayaran, nominal
        FROM pembayaran
        WHERE email=?
        ORDER BY id_pembayaran DESC
        LIMIT 1
    """, (session['email'],))
    data_bayar = cur.fetchone()

    cur.execute("SELECT * FROM siswa WHERE email=? ORDER BY id DESC LIMIT 1", (session['email'],))
    siswa = cur.fetchone()
    conn.close()

    status = data_bayar['status'] if data_bayar else "Belum Bayar"

    rincian = None
    if siswa:
        jenjang = siswa['jenjang'] or 'Kinder A'
        tipe_program = siswa['tipe_program'] or 'Tatap Muka Rutin'
        kelas = siswa['kelas'] or 'Reguler'
        rincian = hitung_biaya_ppdb(jenjang, tipe_program, kelas)

    return render_template(
        'dashboard.html',
        nama=session['nama'],
        status=status,
        siswa=siswa,
        rincian=rincian,
        pembayaran=data_bayar
    )

#HALAMAN TAGIHAN SPP BULANAN (USER)
@app.route('/tagihan_spp', methods=['GET', 'POST'])
def tagihan_spp():
    if 'login' not in session:
        return redirect('/login')

    if session.get('role') == 'admin':
        return redirect('/admin_dashboard')

    if request.method == 'POST':
        return bayar_spp()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT status
        FROM pembayaran
        WHERE email=?
        ORDER BY id_pembayaran DESC
        LIMIT 1
    """, (session['email'],))
    data_bayar = cur.fetchone()

    cur.execute("SELECT * FROM siswa WHERE email=? ORDER BY id DESC LIMIT 1", (session['email'],))
    siswa = cur.fetchone()

    cur.execute("SELECT * FROM pembayaran_spp WHERE email=? ORDER BY id_spp DESC", (session['email'],))
    riwayat_spp = cur.fetchall()
    conn.close()

    status = data_bayar['status'] if data_bayar else "Belum Bayar"

    jenjang = siswa['jenjang'] if (siswa and siswa['jenjang']) else 'Kinder A'
    tipe_program = siswa['tipe_program'] if (siswa and siswa['tipe_program']) else 'Tatap Muka Rutin'
    kelas = siswa['kelas'] if (siswa and siswa['kelas']) else 'Reguler'
    rincian_spp = hitung_spp_bulanan(jenjang, tipe_program, kelas)

    return render_template(
        'tagihan_spp.html',
        nama=session['nama'],
        status=status,
        siswa=siswa,
        rincian_spp=rincian_spp,
        riwayat_spp=riwayat_spp
    )

@app.route('/bayar_spp', methods=['POST'])
def bayar_spp():
    if 'login' not in session:
        return redirect('/login')

    bulan = request.form.get('bulan') or request.form.get('bulan_spp') or time.strftime('%B %Y')
    metode_pembayaran = request.form.get('metode_pembayaran', 'Bank BCA')
    file = request.files.get('bukti_spp') or request.files.get('bukti')

    if not file or file.filename == '':
        flash("Harap unggah file bukti transfer SPP terlebih dahulu!")
        return redirect('/tagihan_spp')

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM siswa WHERE email=? ORDER BY id DESC LIMIT 1", (session['email'],))
    siswa = cur.fetchone()

    nama_siswa = siswa['nama_siswa'] if siswa else session['nama']
    jenjang = siswa['jenjang'] if (siswa and siswa['jenjang']) else 'Kinder A'
    tipe_program = siswa['tipe_program'] if (siswa and siswa['tipe_program']) else 'Tatap Muka Rutin'
    kelas = siswa['kelas'] if (siswa and siswa['kelas']) else 'Reguler'
    rincian_spp = hitung_spp_bulanan(jenjang, tipe_program, kelas)

    folder = os.path.join(BASE_DIR, 'static/bukti')
    os.makedirs(folder, exist_ok=True)
    filename = "SPP_" + str(int(time.time())) + "_" + secure_filename(file.filename)
    file.save(os.path.join(folder, filename))

    tanggal_sekarang = time.strftime('%d-%m-%Y %H:%M')
    cur.execute("""
        INSERT INTO pembayaran_spp (email, nama_siswa, bulan, nominal, metode_pembayaran, bukti, status, tanggal_upload)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (session['email'], nama_siswa, bulan, rincian_spp['total'], metode_pembayaran, filename, 'Menunggu Verifikasi', tanggal_sekarang))
    conn.commit()
    conn.close()

    flash(f"Bukti pembayaran SPP bulan {bulan} berhasil dikirim!")
    return redirect('/tagihan_spp')

#REGISTER DENGAN OTP (LANGKAH 1)
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        nama = request.form['nama'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        no_hp = request.form.get('no_hp', '').strip()

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE email=?", (email,))
        sudah_ada = cur.fetchone()
        conn.close()

        if sudah_ada:
            flash("Email sudah terdaftar! Silakan login atau gunakan menu Lupa Password.")
            return redirect('/register')

        kode_otp = f"{random.randint(100000, 999999)}"
        sukses, pesan = kirim_email_otp(email, nama, kode_otp, 'register')
        if not sukses:
            flash(f"Gagal mengirim kode OTP: {pesan}")
            return redirect('/register')

        session['otp_data'] = {
            'tujuan': 'register',
            'kode': kode_otp,
            'expired_at': int(time.time()) + 300,
            'last_sent': int(time.time()),
            'percobaan': 0,
            'nama': nama,
            'email': email,
            'password_hash': generate_password_hash(password),
            'no_hp': no_hp
        }
        flash("Kode OTP 6 digit telah dikirim ke email Anda.")
        return redirect('/verifikasi_otp')

    return render_template('register.html')

#PENDAFTARAN FORMAL (LANGKAH 2)
@app.route('/pendaftaran', methods=['GET', 'POST'])
def pendaftaran():
    if 'login' not in session:
        return redirect('/login')

    if request.method == 'POST':
        nama = request.form['nama']
        nama_panggilan = request.form['nama_panggilan']
        alamat = request.form['alamat']
        tgl_lahir = request.form['tgl_lahir']
        jenis_kelamin = request.form['jenis_kelamin']
        agama = request.form['agama']
        tinggi_badan = request.form['tinggi_badan']
        berat_badan = request.form['berat_badan']

        nama_ayah = request.form['nama_ayah']
        pekerjaan_ayah = request.form['pekerjaan_ayah']
        nama_ibu = request.form['nama_ibu']
        pekerjaan_ibu = request.form['pekerjaan_ibu']

        jenjang = request.form.get('jenjang', 'Kinder A')
        tipe_program = request.form.get('tipe_program', 'Tatap Muka Rutin')
        kelas = request.form.get('kelas', 'Reguler')

        def save_file(file):
            if file and file.filename != '':
                filename = str(int(time.time())) + "_" + secure_filename(file.filename)
                if not os.path.exists(app.config['UPLOAD_FOLDER']):
                    os.makedirs(app.config['UPLOAD_FOLDER'])
                path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(path)
                return filename
            return None

        kk = save_file(request.files.get('kk'))
        akta = save_file(request.files.get('akta'))
        foto = save_file(request.files.get('foto'))

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO siswa (
                email, nama_siswa, nama_panggilan, tempat_lahir, tanggal_lahir,
                jenis_kelamin, agama, alamat, tinggi_badan, berat_badan,
                nama_ayah, pekerjaan_ayah, nama_ibu, pekerjaan_ibu,
                jenjang, tipe_program, kelas,
                file_kk, file_akta, foto, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session['email'], nama, nama_panggilan, 'Depok', tgl_lahir,
            jenis_kelamin, agama, alamat, tinggi_badan, berat_badan,
            nama_ayah, pekerjaan_ayah, nama_ibu, pekerjaan_ibu,
            jenjang, tipe_program, kelas,
            kk, akta, foto, 'Belum Verifikasi'
        ))

        conn.commit()
        conn.close()

        return redirect(url_for('pembayaran'))

    return render_template('pendaftaran.html')

#PEMBAYARAN & PENINJAUAN (LANGKAH 3)
@app.route('/pembayaran', methods=['GET', 'POST'])
def pembayaran():
    if 'login' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT * FROM siswa WHERE email=? ORDER BY id DESC LIMIT 1", (session['email'],))
    siswa = cur.fetchone()

    if not siswa:
        conn.close()
        flash("Silakan lengkapi formulir pendaftaran siswa terlebih dahulu.")
        return redirect(url_for('pendaftaran'))

    jenjang = siswa['jenjang'] if siswa['jenjang'] else 'Kinder A'
    tipe_program = siswa['tipe_program'] if siswa['tipe_program'] else 'Tatap Muka Rutin'
    kelas = siswa['kelas'] if siswa['kelas'] else 'Reguler'
    rincian = hitung_biaya_ppdb(jenjang, tipe_program, kelas)

    if request.method == 'POST':
        file = request.files['bukti']
        metode_pembayaran = request.form.get('metode_pembayaran', 'Bank BCA')

        folder = os.path.join(BASE_DIR, 'static/bukti')
        if not os.path.exists(folder):
            os.makedirs(folder)

        filename = str(int(time.time())) + "_" + secure_filename(file.filename)
        file.save(os.path.join(folder, filename))

        cur.execute("""
            INSERT INTO pembayaran (email, metode_pembayaran, nominal, bukti, status)
            VALUES (?, ?, ?, ?, ?)
        """, (session['email'], metode_pembayaran, rincian['total'], filename, 'Menunggu Verifikasi'))
        conn.commit()
        conn.close()

        return render_template('terima_kasih.html')

    conn.close()
    return render_template('bukti_pembayaran.html', siswa=siswa, rincian=rincian)

@app.route('/status_pembayaran')
def status_pembayaran():
    if 'login' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT status
        FROM pembayaran
        WHERE email=?
        ORDER BY id_pembayaran DESC
        LIMIT 1
    """, (session['email'],))
    data_bayar = cur.fetchone()

    cur.execute("SELECT id FROM siswa WHERE email=? ORDER BY id DESC LIMIT 1", (session['email'],))
    data_siswa = cur.fetchone()

    if not data_siswa:
        cur.execute("""
            SELECT id FROM siswa
            WHERE (email IS NULL OR email = '') AND nama_siswa LIKE ?
            ORDER BY id DESC LIMIT 1
        """, ('%' + session['nama'] + '%',))
        data_siswa = cur.fetchone()

    conn.close()

    status = data_bayar[0] if data_bayar else "Belum Bayar"
    id_siswa = data_siswa[0] if data_siswa else None

    return render_template('status_pembayaran.html', status=status, id_siswa=id_siswa)

@app.route('/cetak_surat')
@app.route('/cetak_surat/')
@app.route('/download_bukti_user')
@app.route('/download_bukti_user/')
@app.route('/cetak_bukti')
@app.route('/cetak_bukti/')
def download_bukti_user_auto():
    if 'login' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM siswa WHERE email=? ORDER BY id DESC LIMIT 1", (session['email'],))
    data_siswa = cur.fetchone()

    if not data_siswa:
        cur.execute("""
            SELECT id FROM siswa
            WHERE (email IS NULL OR email = '') AND nama_siswa LIKE ?
            ORDER BY id DESC LIMIT 1
        """, ('%' + session['nama'] + '%',))
        data_siswa = cur.fetchone()
    conn.close()

    if not data_siswa:
        flash("Biodata siswa belum ditemukan. Silakan lengkapi formulir pendaftaran siswa terlebih dahulu.")
        return redirect(url_for('pendaftaran'))

    return cetak_bukti(data_siswa[0])

@app.route('/cetak_surat/<id>')
@app.route('/download_bukti_user/<id>')
def download_bukti_user(id):
    if 'login' not in session:
        return redirect('/login')

    return cetak_bukti(id)

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'login' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE email=?", (session['email'],))
    user = cur.fetchone()

    if request.method == 'POST':
        nama = request.form['nama']
        no_hp = request.form['no_hp']
        foto = request.files.get('foto')
        nama_foto = user['foto'] if user and user['foto'] else None

        if foto and foto.filename != '':
            if not os.path.exists(app.config['UPLOAD_FOLDER']):
                os.makedirs(app.config['UPLOAD_FOLDER'])
            nama_foto = secure_filename(foto.filename)
            foto.save(os.path.join(app.config['UPLOAD_FOLDER'], nama_foto))

        cur.execute("""
            UPDATE users
            SET nama=?, no_hp=?, foto=?
            WHERE email=?
        """, (nama, no_hp, nama_foto, session['email']))

        conn.commit()
        session['nama'] = nama
        session['foto'] = nama_foto
        conn.close()
        return redirect('/profile')

    conn.close()
    return render_template('profile.html', user=user)

#DASHBOARD ADMIN
@app.route('/admin_dashboard')
def admin_dashboard():
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    total_user = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM pembayaran WHERE status='Menunggu Verifikasi'")
    pending = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM pembayaran_spp WHERE status='Menunggu Verifikasi'")
    pending_spp = cur.fetchone()[0]

    cur.execute("SELECT COALESCE(SUM(nominal), 0) FROM pembayaran WHERE status='Lunas'")
    total_ppdb = cur.fetchone()[0]

    cur.execute("SELECT COALESCE(SUM(nominal), 0) FROM pembayaran_spp WHERE status='Lunas'")
    total_spp = cur.fetchone()[0]
    conn.close()

    return render_template(
        'admin_dashboard.html',
        total_user=total_user,
        pending=pending,
        pending_spp=pending_spp,
        total_ppdb=total_ppdb,
        total_spp=total_spp
    )

#DATA SISWA (ADMIN)
@app.route('/data_siswa')
def data_siswa():
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM siswa")
    data = cur.fetchall()
    conn.close()

    return render_template('data_siswa.html', siswa=data)

#DETAIL SISWA (ADMIN)
@app.route('/detail_siswa/<id>')
def detail_siswa(id):
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM siswa WHERE id=?", (id,))
    siswa = cur.fetchone()
    conn.close()

    if not siswa:
        return "Data siswa tidak ditemukan!"

    return render_template('detail_siswa.html', siswa=siswa)

#EDIT SISWA (ADMIN)
@app.route('/edit_siswa/<id>', methods=['GET', 'POST'])
def edit_siswa(id):
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()

    if request.method == 'POST':
        nama = request.form['nama_siswa']
        jk = request.form['jenis_kelamin']
        tgl = request.form['tanggal_lahir']
        alamat = request.form['alamat']

        cur.execute("""
            UPDATE siswa
            SET nama_siswa=?, jenis_kelamin=?, tanggal_lahir=?, alamat=?
            WHERE id=?
        """, (nama, jk, tgl, alamat, id))

        conn.commit()
        conn.close()
        return redirect('/data_siswa')

    cur.execute("SELECT * FROM siswa WHERE id=?", (id,))
    siswa = cur.fetchone()
    conn.close()

    return render_template('edit_siswa.html', siswa=siswa)

#HAPUS SISWA (ADMIN)
@app.route('/hapus_siswa/<id>')
def hapus_siswa(id):
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM siswa WHERE id=?", (id,))
    conn.commit()
    conn.close()

    return redirect('/data_siswa')

#DATA PEMBAYARAN PPDB (ADMIN)
@app.route('/data_pembayaran')
def data_pembayaran():
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id_pembayaran, email, bukti, status, metode_pembayaran, nominal
        FROM pembayaran
        ORDER BY id_pembayaran DESC
    """)
    data = cur.fetchall()
    conn.close()

    return render_template('data_pembayaran.html', pembayaran=data)

#VERIFIKASI PEMBAYARAN PPDB (ADMIN)
@app.route('/verifikasi/<id>/<status>')
def verifikasi(id, status):
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        UPDATE pembayaran
        SET status=?
        WHERE id_pembayaran=?
    """, (status, id))

    conn.commit()
    conn.close()

    return redirect('/data_pembayaran')

@app.route('/acc/<int:id>')
def acc(id):
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        UPDATE pembayaran
        SET status='Lunas'
        WHERE id_pembayaran=?
    """, (id,))
    conn.commit()
    conn.close()

    return redirect(url_for('data_pembayaran'))

#DATA & VERIFIKASI SPP BULANAN (ADMIN)
@app.route('/data_spp')
def data_spp():
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM pembayaran_spp ORDER BY id_spp DESC")
    data = cur.fetchall()
    conn.close()

    return render_template('data_spp.html', data_spp=data)

@app.route('/verifikasi_spp/<int:id>/<status>')
def verifikasi_spp(id, status):
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE pembayaran_spp SET status=? WHERE id_spp=?", (status, id))
    conn.commit()
    conn.close()

    return redirect('/data_spp')

#MANAGEMENT USER (ADMIN)
@app.route('/tambah', methods=['POST'])
def tambah_user():
    if session.get('role') != 'admin':
        return "Akses ditolak ❌"

    nama = request.form['nama']
    email = request.form['email']
    password = request.form['password']
    role = request.form['role']

    password_hash = generate_password_hash(password)

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (nama, email, password, role) VALUES (?, ?, ?, ?)",
        (nama, email, password_hash, role)
    )
    conn.commit()
    conn.close()

    return redirect(url_for('admin_dashboard'))

@app.route('/hapus/<int:id>')
def hapus_user(id):
    if session.get('role') != 'admin':
        return "Akses ditolak ❌"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE id=?", (id,))
    conn.commit()
    conn.close()

    return redirect(url_for('admin_dashboard'))

#REKAPITULASI DATA SISWA TAHUN AJARAN BARU
@app.route('/cetak_pdf')
def cetak_pdf():
    if session.get('role') != 'admin':
        return "Akses Ditolak!"

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.nama_siswa, s.jenis_kelamin, s.alamat, p.status
        FROM siswa s
        LEFT JOIN pembayaran p ON s.email = p.email OR p.status IN ('Lunas', 'Disetujui', 'Diterima')
        GROUP BY s.id
    """)
    data_siswa = cur.fetchall()
    conn.close()

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    elements = []
    styles = getSampleStyleSheet()

    logo_path = os.path.join(BASE_DIR, "static/image/logo-transparent.png")
    logo = Image(logo_path, width=65, height=65) if os.path.exists(logo_path) else Paragraph("", styles['Normal'])

    header_text = Paragraph(
        """
        <font size="14" color="#01579b"><b>PANITIA PENERIMAAN PESERTA DIDIK BARU (PPDB)</b></font><br/>
        <font size="12" color="#0288d1"><b>TK TADIKA PURI DEPOK</b></font><br/>
        <font size="8" color="#475569">Griya Depok Asri Blok C2/6, Mekar Jaya, Kec. Sukmajaya, Kota Depok, Jawa Barat<br/>
        Telp: (021) 7709548 | Email: tktadikapuriad@gmail.com</font>
        """,
        styles['Normal']
    )

    kop_table = Table([[logo, header_text]], colWidths=[75, 465])
    kop_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('LINEBELOW', (0,0), (-1,-1), 2, colors.HexColor('#01579b')),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
    ]))
    elements.append(kop_table)
    elements.append(Spacer(1, 15))

    title = Paragraph("<font size='12' color='#01579b'><b>REKAPITULASI DATA SISWA (TAHUN AJARAN BARU)</b></font>", styles['Title'])
    elements.append(title)
    elements.append(Spacer(1, 15))

    table_data = [[
        Paragraph('<b>No</b>', styles['Normal']),
        Paragraph('<b>Nama Lengkap Siswa</b>', styles['Normal']),
        Paragraph('<b>L/P</b>', styles['Normal']),
        Paragraph('<b>Alamat Domisili</b>', styles['Normal']),
        Paragraph('<b>Status</b>', styles['Normal'])
    ]]

    no = 1
    for s in data_siswa:
        table_data.append([
            str(no),
            Paragraph(s[0] if s[0] else '-', styles['Normal']),
            'L' if s[1] == 'Laki-laki' else 'P',
            Paragraph(s[2] if s[2] else '-', styles['Normal']),
            'Diterima'
        ])
        no += 1

    tabel_laporan = Table(table_data, colWidths=[30, 160, 45, 215, 90])
    tabel_laporan.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#01579b')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('ALIGN', (0,0), (0,-1), 'CENTER'),
        ('ALIGN', (2,0), (2,-1), 'CENTER'),
        ('ALIGN', (4,0), (4,-1), 'CENTER'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8fafc')])
    ]))
    elements.append(tabel_laporan)
    elements.append(Spacer(1, 25))

    ttd_data = [
        ['', 'Depok, ' + time.strftime('%d %B %Y')],
        ['', 'Kepala Sekolah TK Tadika Puri'],
        ['', ''],
        ['', '( Hj. Nurhayati, S.Pd. )']
    ]
    ttd_table = Table(ttd_data, colWidths=[320, 220])
    ttd_table.setStyle(TableStyle([
        ('ALIGN', (1,0), (1,-1), 'CENTER'),
        ('FONTNAME', (1,3), (1,3), 'Helvetica-Bold')
    ]))
    elements.append(ttd_table)

    doc.build(elements)
    buffer.seek(0)
    response = make_response(buffer.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = 'inline; filename=rekapitulasi_siswa_tahun_ajaran_baru.pdf'
    return response

#SURAT PENERIMAAN INDIVIDUAL PER SISWA (PDF REPORTLAB)
@app.route('/cetak_bukti/<id>')
def cetak_bukti(id):
    if 'login' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()
    if session.get('role') == 'admin':
        cur.execute("""
            SELECT nama_siswa, nama_panggilan, tempat_lahir, tanggal_lahir,
                   jenis_kelamin, agama, alamat, nama_ayah, nama_ibu
            FROM siswa
            WHERE id=?
        """, (id,))
    else:
        cur.execute("""
            SELECT nama_siswa, nama_panggilan, tempat_lahir, tanggal_lahir,
                   jenis_kelamin, agama, alamat, nama_ayah, nama_ibu
            FROM siswa
            WHERE id=? AND (email=? OR ((email IS NULL OR email = '') AND nama_siswa LIKE ?))
        """, (id, session['email'], '%' + session['nama'] + '%'))
    siswa = cur.fetchone()
    conn.close()

    if not siswa:
        return "Data siswa tidak ditemukan atau Anda tidak memiliki akses!", 403

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    elements = []
    styles = getSampleStyleSheet()

    logo_path = os.path.join(BASE_DIR, "static/image/logo-transparent.png")
    logo = Image(logo_path, width=65, height=65) if os.path.exists(logo_path) else Paragraph("", styles['Normal'])

    header_text = Paragraph(
        """
        <font size="14" color="#01579b"><b>PANITIA PENERIMAAN PESERTA DIDIK BARU (PPDB)</b></font><br/>
        <font size="12" color="#0288d1"><b>TK TADIKA PURI DEPOK</b></font><br/>
        <font size="8" color="#475569">Griya Depok Asri Blok C2/6, Mekar Jaya, Kec. Sukmajaya, Kota Depok, Jawa Barat<br/>
        Telp: (021) 7709548 | Email: tktadikapuriad@gmail.com</font>
        """,
        styles['Normal']
    )

    kop_table = Table([[logo, header_text]], colWidths=[75, 455])
    kop_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('LINEBELOW', (0,0), (-1,-1), 2, colors.HexColor('#01579b')),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
    ]))
    elements.append(kop_table)
    elements.append(Spacer(1, 20))

    elements.append(Paragraph("<font size='13' color='#01579b'><b><u>SURAT KETERANGAN PENERIMAAN SISWA BARU</u></b></font>", styles['Normal']))
    elements.append(Spacer(1, 15))

    pesan = Paragraph(
        "Selamat! Berdasarkan hasil verifikasi berkas dan pembayaran administrasi PPDB TK Tadika Puri, dengan ini menyatakan bahwa calon siswa di bawah ini <b>RESMI DITERIMA</b> sebagai siswa baru:",
        styles['Normal']
    )
    elements.append(pesan)
    elements.append(Spacer(1, 15))

    nama_ayah = siswa[7] if siswa[7] else '-'
    nama_ibu = siswa[8] if siswa[8] else '-'

    detail_data = [
        ['Nama Lengkap', ':', siswa[0]],
        ['Nama Panggilan', ':', siswa[1] if siswa[1] else '-'],
        ['Tempat, Tgl Lahir', ':', f"{siswa[2]}, {siswa[3]}"],
        ['Jenis Kelamin', ':', siswa[4]],
        ['Agama', ':', siswa[5] if siswa[5] else '-'],
        ['Alamat Domisili', ':', siswa[6] if siswa[6] else '-'],
        ['Nama Orang Tua', ':', f"Ayah: {nama_ayah} | Ibu: {nama_ibu}"],
        ['Status Pendaftaran', ':', 'DITERIMA / LUNAS']
    ]

    tabel_biodata = Table(detail_data, colWidths=[130, 20, 380])
    tabel_biodata.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('PADDING', (0,0), (-1,-1), 6),
        ('FONTNAME', (0,0), (0,-1), 'Helvetica-Bold'),
    ]))
    elements.append(tabel_biodata)
    elements.append(Spacer(1, 20))

    pesan_penutup = Paragraph(
        "Demikian surat keterangan ini diterbitkan untuk dipergunakan sebagaimana mestinya. Silakan simpan surat ini sebagai bukti pendaftaran resmi.",
        styles['Normal']
    )
    elements.append(pesan_penutup)
    elements.append(Spacer(1, 30))

    ttd_data = [
        ['', 'Depok, ' + time.strftime('%d %B %Y')],
        ['', 'Kepala Sekolah TK Tadika Puri'],
        ['', ''],
        ['', '( Hj. Nurhayati, S.Pd. )']
    ]
    ttd_table = Table(ttd_data, colWidths=[310, 220])
    ttd_table.setStyle(TableStyle([
        ('ALIGN', (1,0), (1,-1), 'CENTER'),
        ('FONTNAME', (1,3), (1,3), 'Helvetica-Bold')
    ]))
    elements.append(ttd_table)

    doc.build(elements)
    buffer.seek(0)
    nama_file_pdf = secure_filename(f"Surat_Penerimaan_{siswa[0]}.pdf") or "Surat_Penerimaan.pdf"
    response = make_response(buffer.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename="{nama_file_pdf}"'
    return response

# ================= LUPA PASSWORD, OTP & RESET PASSWORD =================
@app.route('/lupa_password', methods=['GET', 'POST'])
def lupa_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT nama, email FROM users WHERE email=?", (email,))
        user = cur.fetchone()
        conn.close()

        if not user:
            flash("Email tidak ditemukan dalam sistem PPDB!")
            return redirect('/lupa_password')

        kode_otp = f"{random.randint(100000, 999999)}"
        sukses, pesan = kirim_email_otp(email, user[0], kode_otp, 'lupa_password')
        if not sukses:
            flash(f"Gagal mengirim kode OTP: {pesan}")
            return redirect('/lupa_password')

        session['otp_data'] = {
            'tujuan': 'lupa_password',
            'kode': kode_otp,
            'expired_at': int(time.time()) + 300,
            'last_sent': int(time.time()),
            'percobaan': 0,
            'nama': user[0],
            'email': email
        }
        flash("Kode OTP 6 digit telah dikirim ke email Anda.")
        return redirect('/verifikasi_otp')

    return render_template('lupa_password.html')


@app.route('/verifikasi_otp', methods=['GET', 'POST'])
def verifikasi_otp():
    otp_data = session.get('otp_data')
    if not otp_data:
        flash("Sesi verifikasi tidak ditemukan atau sudah berakhir. Silakan ulangi.")
        return redirect('/login')

    sisa_detik = max(0, otp_data['expired_at'] - int(time.time()))

    if request.method == 'POST':
        input_otp = request.form.get('otp', '').strip()

        if int(time.time()) > otp_data['expired_at']:
            flash("Kode OTP sudah kedaluwarsa. Silakan klik Kirim Ulang Kode OTP.")
            return redirect('/verifikasi_otp')

        if input_otp != otp_data['kode']:
            otp_data['percobaan'] = otp_data.get('percobaan', 0) + 1
            if otp_data['percobaan'] >= 5:
                session.pop('otp_data', None)
                flash("Terlalu banyak percobaan salah. Silakan ulangi dari awal.")
                return redirect('/login')
            session['otp_data'] = otp_data
            flash(f"Kode OTP salah! Sisa percobaan: {5 - otp_data['percobaan']} kali.")
            return redirect('/verifikasi_otp')

        tujuan = otp_data['tujuan']
        email = otp_data['email']

        if tujuan == 'register':
            conn = get_db()
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE email=?", (email,))
            if not cur.fetchone():
                cur.execute(
                    "INSERT INTO users (nama, email, password, role, no_hp) VALUES (?, ?, ?, ?, ?)",
                    (otp_data['nama'], email, otp_data['password_hash'], 'user', otp_data['no_hp'])
                )
                conn.commit()
            conn.close()

            session['login'] = True
            session['nama'] = otp_data['nama']
            session['email'] = email
            session['role'] = 'user'
            session.pop('otp_data', None)

            flash("Email berhasil diverifikasi! Silakan lengkapi formulir pendaftaran siswa.")
            return redirect(url_for('pendaftaran'))

        elif tujuan == 'lupa_password':
            session.pop('otp_data', None)
            session['reset_verified_email'] = email
            flash("OTP terverifikasi! Silakan buat password baru Anda.")
            return redirect('/reset-password')

    return render_template(
        'verifikasi_otp.html',
        email=otp_data['email'],
        tujuan=otp_data['tujuan'],
        sisa_detik=sisa_detik
    )


@app.route('/kirim_ulang_otp', methods=['POST'])
def kirim_ulang_otp():
    otp_data = session.get('otp_data')
    if not otp_data:
        flash("Sesi verifikasi berakhir. Silakan ulangi dari awal.")
        return redirect('/login')

    sekarang = int(time.time())
    if sekarang - otp_data.get('last_sent', 0) < 30:
        sisa_tunggu = 30 - (sekarang - otp_data.get('last_sent', 0))
        flash(f"Tunggu {sisa_tunggu} detik sebelum meminta kode OTP baru.")
        return redirect('/verifikasi_otp')

    kode_baru = f"{random.randint(100000, 999999)}"
    sukses, pesan = kirim_email_otp(otp_data['email'], otp_data['nama'], kode_baru, otp_data['tujuan'])
    if not sukses:
        flash(f"Gagal mengirim ulang OTP: {pesan}")
        return redirect('/verifikasi_otp')

    otp_data['kode'] = kode_baru
    otp_data['expired_at'] = sekarang + 300
    otp_data['last_sent'] = sekarang
    otp_data['percobaan'] = 0
    session['otp_data'] = otp_data

    flash("Kode OTP baru telah dikirim ke email Anda.")
    return redirect('/verifikasi_otp')


@app.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    email_terverifikasi = session.get('reset_verified_email')
    if not email_terverifikasi:
        flash("Silakan verifikasi kode OTP terlebih dahulu sebelum mengubah password.")
        return redirect('/lupa_password')

    if request.method == 'POST':
        password_baru = request.form.get('password_baru', '')

        if len(password_baru) < 4:
            flash("Password baru minimal 4 karakter!")
            return redirect('/reset-password')

        password_hash = generate_password_hash(password_baru)
        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE users SET password=? WHERE email=?", (password_hash, email_terverifikasi))
        conn.commit()
        conn.close()

        session.pop('reset_verified_email', None)
        flash("Password berhasil direset! Silakan login.")
        return redirect(url_for('login'))

    return render_template('reset_password.html', email=email_terverifikasi)

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

if __name__ == '__main__':
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=True
    )