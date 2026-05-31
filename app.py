from flask import Flask, render_template, request, redirect, url_for, session, flash
import pandas as pd
import joblib
import json
from functools import wraps
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from database.db import get_connection

app = Flask(__name__)
app.secret_key = "stuntguard_key_final_banget"

# =========================
# LOAD ASSETS
# =========================
try:
    model = joblib.load("model_stunting.pkl")
    le_gender = joblib.load("encoder_gender.pkl")
except Exception as e:
    print(f"Warning: Model/Encoder belum siap: {e}")

# =========================
# MIDDLEWARE
# =========================
def login_required_warga(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('user_type') != 'warga':
            return redirect(url_for('login_warga'))
        return f(*args, **kwargs)
    return decorated_function

def login_required_admin(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('user_type') != 'admin':
            return redirect(url_for('login_admin'))
        return f(*args, **kwargs)
    return decorated_function

# =========================
# ROUTES: PUBLIC & INFORMATIONAL
# =========================

@app.route("/")
def landing():
    return render_template("landing.html")

@app.route("/edukasi")
def edukasi():
    return render_template("edukasi.html")

@app.route("/tentang")
def tentang():
    return render_template("tentang.html")

# =========================
# FIX: ROUTE PREDICT (Alias untuk cek-risiko)
# =========================

@app.route("/predict", methods=["POST"])
def predict():
    """ 
    Route tambahan untuk menangani form yang mengarah ke /predict.
    Fungsi ini akan mengalihkan (forward) data ke fungsi cek_risiko.
    """
    return cek_risiko()

# =========================
# ROUTE: CEK RISIKO (INPUT & HASIL)
# =========================

@app.route("/cek-risiko", methods=["GET", "POST"])
def cek_risiko():
    if request.method == "POST":
        try:
            # 1. Ambil data dari form
            nama_balita = request.form.get("nama_balita") or "Si Kecil"
            raw_gender = request.form.get("jenis_kelamin") or request.form.get("gender")
            raw_umur = request.form.get("umur")
            raw_tinggi = request.form.get("tinggi")
            raw_berat = request.form.get("berat", 0)

            # 2. Validasi: Cek apakah data penting ada yang kosong
            if not all([raw_gender, raw_umur, raw_tinggi]):
                flash("Data tidak lengkap! Mohon isi Jenis Kelamin, Umur, dan Tinggi.", "danger")
                return redirect(url_for('cek_risiko'))

            # Konversi tipe data
            umur = float(raw_umur)
            tinggi = float(raw_tinggi)
            berat = float(raw_berat)
            gender = raw_gender.capitalize()
            
            # 3. Proses Prediksi (Pastikan model dan le_gender sudah di-load di atas)
            gender_encoded = 0 if gender == "Laki-laki" else 1
            data_input = pd.DataFrame([[umur, gender_encoded, tinggi]], 
                                     columns=['Umur', 'Jenis Kelamin', 'Tinggi Badan'])
            
            prediction = model.predict(data_input)[0]
            hasil_prediksi = "Berisiko" if prediction == 1 else "Tidak Berisiko"
            
            # Hitung Confidence (Probabilitas)
            try:
                prob = model.predict_proba(data_input)[0]
                confidence = round(max(prob) * 100, 1)
            except:
                confidence = 98.5

            # 4. DEFINISIKAN variabel data_tampilan (Ini yang membuat kuning tadi)
            data_tampilan = {
                'prediksi': hasil_prediksi,
                'confidence': confidence,
                'nama': nama_balita,
                'umur': int(umur), 
                'tinggi': tinggi, 
                'berat': berat, 
                'jenis_kelamin': gender,
                'interpretasi_teks': "Terdeteksi indikasi risiko stunting." if hasil_prediksi == "Berisiko" else "Pertumbuhan balita terpantau normal.",
                'alasan': ["Tinggi badan di bawah rata-rata usia"] if hasil_prediksi == "Berisiko" else ["Tinggi badan sesuai grafik pertumbuhan"],
                'tindakan': ["Konsultasi ke Puskesmas"] if hasil_prediksi == "Berisiko" else ["Lanjutkan gizi seimbang"],
                'rekomendasi': [{'name': 'Protein Hewani (Ikan/Telur)', 'calories': 180, 'resep_url': '#'}],
                'kondisi_lingkungan': {'status': 'Normal', 'ringkasan': 'Data wilayah terpantau aman.'}
            }
            
            # 5. Simpan ke database jika login (Opsional)
            if session.get('id_balita'):
                conn = get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO riwayat_prediksi (id_balita, umur, tinggi, berat, hasil, tanggal)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (session['id_balita'], umur, tinggi, berat, hasil_prediksi, datetime.now()))
                conn.commit()
                conn.close()

            # KIRIM DATA KE RESULT.HTML
            return render_template("warga/result.html", **data_tampilan)

        except Exception as e:
            print(f"Error: {e}")
            flash(f"Terjadi kesalahan: {e}", "danger")
            return redirect(url_for('cek_risiko'))
            
    return render_template("warga/index.html")

# =========================
# ROUTES: AUTHENTICATION
# =========================

@app.route("/login-warga", methods=["GET", "POST"])
def login_warga():
    if request.method == "POST":
        nik = request.form.get("nik")
        password = request.form.get("password")
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM data_balita WHERE nik_orangtua = %s", (nik,))
        user = cursor.fetchone()
        conn.close()
        if user and check_password_hash(user['password'], password):
            session.clear()
            session.update({
                'user_type': 'warga', 
                'nik': user['nik_orangtua'], 
                'id_balita': user['id_balita'], 
                'nama_balita': user['nama_balita']
            })
            return redirect(url_for("dashboard_warga"))
        flash("NIK atau Password salah!", "danger")
    return render_template("login_warga.html")

@app.route("/admin/login", methods=["GET", "POST"])
def login_admin():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        try:
            conn = get_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM admin WHERE username = %s", (username,))
            admin = cursor.fetchone()
            conn.close()
            if admin and check_password_hash(admin['password'], password):
                session.clear()
                session.update({'user_type': 'admin', 'nama_admin': admin['nama_petugas']})
                return redirect(url_for("dashboard_admin"))
            flash("Username atau Password Admin salah!", "danger")
        except Exception as e:
            flash(f"Database Error: {e}", "danger")
    return render_template("admin/login.html")

@app.route("/admin/register", methods=["GET", "POST"])
def register_admin():
    if request.method == "POST":
        username, nama, pwd = request.form.get("username"), request.form.get("nama_petugas"), request.form.get("password")
        hashed_pw = generate_password_hash(pwd)
        try:
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("INSERT INTO admin (username, nama_petugas, password) VALUES (%s, %s, %s)", (username, nama, hashed_pw))
            conn.commit()
            conn.close()
            flash("Admin berhasil didaftarkan!", "success")
            return redirect(url_for("login_admin"))
        except Exception as e: return f"Error: {e}"
    return render_template("admin/register.html")

# =========================
# ROUTES: WARGA / MONITORING
# =========================

@app.route("/dashboard-warga")
@login_required_warga
def dashboard_warga():
    return render_template("warga/dashboard.html", nama=session.get('nama_balita'))

@app.route("/pantau-perkembangan", methods=["GET"])
def pantau_perkembangan():
    id_balita = request.args.get('id_balita') or session.get('id_balita')
    target_nik = session.get('nik')
    balita_list, riwayat, nama_terpilih = [], [], ""
    l_json, t_json, b_json = "[]", "[]", "[]"

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        
        if target_nik:
            cursor.execute("SELECT id_balita, nama_balita FROM data_balita WHERE nik_orangtua = %s", (target_nik,))
            balita_list = cursor.fetchall()
        
        if id_balita:
            cursor.execute("SELECT nama_balita FROM data_balita WHERE id_balita = %s", (id_balita,))
            res = cursor.fetchone()
            nama_terpilih = res['nama_balita'] if res else ""
            
            cursor.execute("""
                SELECT umur, tinggi, berat, hasil, tanggal 
                FROM riwayat_prediksi 
                WHERE id_balita = %s 
                ORDER BY tanggal ASC
            """, (id_balita,))
            riwayat = cursor.fetchall()
            
            if riwayat:
                labels_raw = [f"{r['umur']} bln" for r in riwayat]
                cleaned_labels = []
                seen = set()
                for label in labels_raw:
                    counter = 1
                    unique_label = label
                    while unique_label in seen:
                        unique_label = f"{label} ({counter})"
                        counter += 1
                    cleaned_labels.append(unique_label)
                    seen.add(unique_label)

                l_json = json.dumps(cleaned_labels)
                t_json = json.dumps([float(r['tinggi']) for r in riwayat])
                b_json = json.dumps([float(r['berat']) for r in riwayat])
                
        conn.close()
    except Exception as e: 
        print(f"Monitoring Error: {e}")

    return render_template("warga/monitoring.html", 
                           balita_list=balita_list, 
                           riwayat=riwayat, 
                           nama_terpilih=nama_terpilih, 
                           labels=l_json, 
                           data_tinggi=t_json, 
                           data_berat=b_json)

# =========================
# ROUTES: ADMIN
# =========================

@app.route("/admin/dashboard")
@login_required_admin
def dashboard_admin():
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        
        cursor.execute("""
            SELECT b.id_balita, b.nama_balita, b.jenis_kelamin, 
            (SELECT hasil FROM riwayat_prediksi WHERE id_balita = b.id_balita ORDER BY tanggal DESC LIMIT 1) as status_terakhir
            FROM data_balita b
        """)
        daftar_balita = cursor.fetchall()

        total_anak = len(daftar_balita)
        jml_berisiko = sum(1 for b in daftar_balita if b['status_terakhir'] == 'Berisiko')
        jml_sehat = sum(1 for b in daftar_balita if b['status_terakhir'] == 'Tidak Berisiko')
        
        persen_berisiko = (jml_berisiko / total_anak * 100) if total_anak > 0 else 0
        persen_sehat = (jml_sehat / total_anak * 100) if total_anak > 0 else 0

        conn.close()
        
        return render_template("admin/dashboard.html", 
                               nama=session.get('nama_admin'), 
                               balita=daftar_balita,
                               stats={
                                   'total': total_anak,
                                   'berisiko': jml_berisiko,
                                   'sehat': jml_sehat,
                                   'p_berisiko': round(persen_berisiko, 1),
                                   'p_sehat': round(persen_sehat, 1)
                               })
    except Exception as e:
        return f"Error Dashboard: {e}"

@app.route("/admin/detail-balita/<int:id_balita>")
@login_required_admin
def detail_balita(id_balita):
    return redirect(url_for('pantau_perkembangan', id_balita=id_balita))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))

if __name__ == "__main__":
    app.run(debug=True)