import streamlit as st
import pandas as pd
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
import qrcode
import io
import os
import re
import time
import base64
import json
import urllib.request
import glob
import textwrap

try:
    from PyPDF2 import PdfReader, PdfWriter, Transformation
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
except ImportError:
    st.error("⚠️ Library 'PyPDF2' dan 'reportlab' belum terinstall.")
    st.stop()

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload, MediaIoBaseDownload

st.set_page_config(
    page_title="Letter of Authorization - Sriwijaya Air & NAM Air",
    page_icon="✈️",
    layout="wide"
)

# ==================== KONTROL TAMPILAN HEADER & MOBILE ====================
st.markdown(
    """
    <style>
    /* 1. BERI TIANG PENYANGGA PADA HEADER AGAR TIDAK KEMPIS SAAT TOMBOL KANAN HILANG */
    [data-testid="stHeader"] {
        min-height: 4.5rem !important;
        background: transparent !important;
    }
    
    /* 2. JADIKAN TOMBOL KANAN (FORK, GITHUB, TITIK TIGA) KACA/TRANSPARAN (KEBAL KLIK) */
    [data-testid="stToolbarActions"],
    .stAppDeployButton,
    #MainMenu {
        opacity: 0 !important;
        pointer-events: none !important;
    }
    
    /* 3. MUNCULKAN PANAH SIDEBAR DENGAN KOTAK BIRU GELAP AGAR KONTRAS */
    [data-testid="collapsedControl"] {
        display: flex !important;
        visibility: visible !important;
        opacity: 1 !important;
        background-color: #0b1d3a !important;
        border-radius: 8px !important;
        padding: 5px !important;
        margin-top: 5px !important;
        margin-left: 5px !important;
        z-index: 999999 !important;
    }
    [data-testid="collapsedControl"] svg {
        fill: #ffffff !important;
        color: #ffffff !important;
    }
    
    /* 4. MATIKAN TULISAN "HOSTED WITH STREAMLIT" DI POJOK BAWAH */
    [class*="viewerBadge"] {
        display: none !important;
    }

    /* 5. SEMBUNYIKAN MENU "APP" DI SIDEBAR */
    [data-testid="stSidebarNav"] ul li:first-child {
        display: none !important;
    }
    
    /* 6. SEMBUNYIKAN GARIS WARNA-WARNI & FOOTER STREAMLIT */
    [data-testid="stDecoration"], footer {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True
)

# ---------------------------------------------------------
# GOOGLE API & INIT
# ---------------------------------------------------------
SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
SHEET_COLUMNS = ["nomor_induk", "nama", "nik_emp", "jabatan", "kategori", "role", "perusahaan", "no_hp", "distrik", "exp_dg_cert", "url_foto", "url_license", "tgl_submit", "status_verifikasi", "catatan_admin", "status_ujian", "nilai", "tgl_ujian", "loa_valid_until", "no_loa_in", "no_loa_sj", "jawaban_ujian"]
TAB_NAME = "DataPesertaLoA"

# Folder Google Drive tujuan penyimpanan foto & sertifikat (Uploads_LoA_DG)
DRIVE_UPLOAD_FOLDER_ID = "12YtPRO-uBNvOzbxHs43EKJt7UatxxS7b".strip()

def get_credentials():
    try:
        if "gcp_service_account" in st.secrets:
            creds_info = dict(st.secrets["gcp_service_account"])
        else:
            creds_info = dict(st.secrets)
            
        if not creds_info or "private_key" not in creds_info:
            return None

        if "private_key" in creds_info:
            pk = str(creds_info["private_key"])
            pk = pk.replace("\\n", "\n").replace("\n", "\n")
            creds_info["private_key"] = pk.strip()
            
        return Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    except Exception:
        return None

def init_google_resources():
    creds = get_credentials()
    if not creds: 
        return None, None, None, DRIVE_UPLOAD_FOLDER_ID, DRIVE_UPLOAD_FOLDER_ID
    try:
        s_drv = build("drive", "v3", credentials=creds, cache_discovery=False)
        s_sht = build("sheets", "v4", credentials=creds, cache_discovery=False)
        sid, fid, lid = "", "", ""
        
        try:
            if "google_drive" in st.secrets:
                sid = str(st.secrets["google_drive"].get("spreadsheet_id", "")).strip()
                fid = str(st.secrets["google_drive"].get("folder_id_photos", "")).strip()
                lid = str(st.secrets["google_drive"].get("folder_id_licenses", "")).strip()
        except Exception:
            pass
            
        spreadsheet_valid = False
        if sid and s_sht:
            try:
                s_sht.spreadsheets().get(spreadsheetId=sid).execute()
                spreadsheet_valid = True
            except Exception:
                spreadsheet_valid = False
                
        if not spreadsheet_valid and s_drv:
            try:
                res = s_drv.files().list(pageSize=10, q="name = 'DG_Awareness_Database' and mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false", fields="files(id, name)").execute()
                files = res.get("files", [])
                if files:
                    sid = files[0]["id"]
                else:
                    spreadsheet_body = {"properties": {"title": "DG_Awareness_Database"}}
                    new_sheet = s_sht.spreadsheets().create(body=spreadsheet_body, fields="spreadsheetId").execute()
                    sid = new_sheet.get("spreadsheetId")
            except Exception:
                pass

        # Kunci default folder foto & sertifikat ke Uploads_LoA_DG
        if not fid:
            fid = DRIVE_UPLOAD_FOLDER_ID
        if not lid:
            lid = DRIVE_UPLOAD_FOLDER_ID

        if s_sht and sid:
            try:
                sm = s_sht.spreadsheets().get(spreadsheetId=sid).execute()
                s_names = [s['properties']['title'] for s in sm.get('sheets', [])]
                if TAB_NAME not in s_names:
                    s_sht.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": [{"addSheet": {"properties": {"title": TAB_NAME}}}]}).execute()
                    s_sht.spreadsheets().values().update(spreadsheetId=sid, range=f"{TAB_NAME}!A1", valueInputOption="USER_ENTERED", body={"values": [SHEET_COLUMNS]}).execute()
            except Exception:
                pass

        return s_sht, s_drv, sid, fid, lid
    except Exception:
        return None, None, None, DRIVE_UPLOAD_FOLDER_ID, DRIVE_UPLOAD_FOLDER_ID

service_sheets, service_drive, SPREADSHEET_ID, FOLDER_FOTO_ID, FOLDER_LICENSE_ID = init_google_resources()

# ---------------------------------------------------------
# HELPER GOOGLE DRIVE (EXTRACT ID, DOWNLOAD, & UPLOAD)
# ---------------------------------------------------------
def extract_drive_file_id(url_or_id: str):
    if not url_or_id:
        return None
    s = str(url_or_id).strip()
    patterns = [
        r"/file/d/([a-zA-Z0-9_-]+)",
        r"[?&]id=([a-zA-Z0-9_-]+)",
        r"/d/([a-zA-Z0-9_-]+)"
    ]
    for pat in patterns:
        m = re.search(pat, s)
        if m:
            return m.group(1)
    return None

@st.cache_data(ttl=600, show_spinner=False)
def download_drive_bytes_cached(file_id: str):
    if not file_id:
        return None
    # 1. Prioritas utama: Download terotentikasi langsung via Google Drive API
    if service_drive:
        try:
            request = service_drive.files().get_media(fileId=file_id, supportsAllDrives=True)
            fh = io.BytesIO()
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            fh.seek(0)
            data = fh.getvalue()
            if data:
                return data
        except Exception:
            pass

    # 2. Fallback: Download via direct public URL
    try:
        direct_url = f"https://drive.google.com/uc?export=download&id={file_id}"
        req = urllib.request.Request(direct_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as response:
            data = response.read()
            if data:
                return data
    except Exception:
        pass
    return None

def get_file_bytes_anywhere(file_url: str, local_glob_pattern: str = ""):
    """Ambil bytes file dari lokal (jika masih ada) atau otomatis tarik dari Google Drive."""
    url_clean = str(file_url or "").strip()

    # Cek path lokal dulu (paling cepat)
    if url_clean and not url_clean.startswith("http") and os.path.exists(url_clean):
        try:
            with open(url_clean, "rb") as f:
                return f.read(), os.path.basename(url_clean)
        except Exception:
            pass

    if local_glob_pattern:
        matches = glob.glob(local_glob_pattern)
        if matches and os.path.exists(matches[0]):
            try:
                with open(matches[0], "rb") as f:
                    return f.read(), os.path.basename(matches[0])
            except Exception:
                pass

    # Jika di lokal sudah terhapus / berupa URL Google Drive -> ambil dari Drive
    if url_clean.startswith("http"):
        fid = extract_drive_file_id(url_clean)
        if fid:
            data = download_drive_bytes_cached(fid)
            if data:
                return data, f"drive_{fid}"
        else:
            try:
                req = urllib.request.Request(url_clean, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8) as response:
                    return response.read(), "downloaded_file"
            except Exception:
                pass

    return None, None

def upload_file_handler(uploaded_file, folder_id, filename):
    os.makedirs("uploads", exist_ok=True)
    safe_fn = "".join(c for c in filename if c.isalnum() or c in ("_", "-", ".")).rstrip()
    l_path = f"uploads/{safe_fn}"
    file_bytes = uploaded_file.getvalue()

    # Simpan salinan lokal sebagai cache cepat
    try:
        with open(l_path, "wb") as f:
            f.write(file_bytes)
    except Exception:
        pass

    target_folder = folder_id or DRIVE_UPLOAD_FOLDER_ID
    if service_drive and target_folder:
        try:
            ext_lower = safe_fn.lower()
            if ext_lower.endswith((".jpg", ".jpeg")):
                mimetype = "image/jpeg"
            elif ext_lower.endswith(".png"):
                mimetype = "image/png"
            elif ext_lower.endswith(".pdf"):
                mimetype = "application/pdf"
            else:
                mimetype = uploaded_file.type or "application/octet-stream"

            file_metadata = {"name": safe_fn, "parents": [target_folder]}
            media = MediaIoBaseUpload(io.BytesIO(file_bytes), mimetype=mimetype, resumable=True)
            f_d = service_drive.files().create(
                body=file_metadata,
                media_body=media,
                fields="id, webViewLink",
                supportsAllDrives=True
            ).execute()

            file_id = f_d.get("id")
            if file_id:
                try:
                    service_drive.permissions().create(
                        fileId=file_id,
                        body={"role": "reader", "type": "anyone"},
                        supportsAllDrives=True
                    ).execute()
                except Exception:
                    pass
                return f_d.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"
        except Exception as e:
            st.warning(f"⚠️ Gagal upload `{safe_fn}` ke Google Drive: {e}. Sementara memakai path lokal.")
    else:
        st.warning("⚠️ Koneksi Google Drive belum aktif. File sementara disimpan di lokal.")

    return l_path

# ---------------------------------------------------------
# MASTER DISTRIK PERMANEN (SAFE & ROBUST)
# ---------------------------------------------------------
DISTRIK_FILE = "distrik_db.json"
DISTRIK_TAB_NAME = "MasterDistrik"

def load_distrik():
    default_d = ["CGK - Jakarta", "SUB - Surabaya", "DPS - Denpasar", "KNO - Medan", "UPG - Makassar", "PLM - Palembang"]
    if service_sheets and SPREADSHEET_ID:
        try:
            sheet_metadata = service_sheets.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
            sheets = sheet_metadata.get('sheets', '')
            sheet_names = [s['properties']['title'] for s in sheets]
            
            if DISTRIK_TAB_NAME in sheet_names:
                r = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_ID, range=f"{DISTRIK_TAB_NAME}!A1:A").execute()
                v = r.get("values", [])
                if v:
                    d_list = [row[0] for row in v if row and str(row[0]).strip()]
                    if d_list:
                        try:
                            with open(DISTRIK_FILE, "w", encoding="utf-8") as f:
                                json.dump(d_list, f, ensure_ascii=False, indent=4)
                        except:
                            pass
                        return d_list
            else:
                service_sheets.spreadsheets().batchUpdate(
                    spreadsheetId=SPREADSHEET_ID, 
                    body={"requests": [{"addSheet": {"properties": {"title": DISTRIK_TAB_NAME}}}]}
                ).execute()
                service_sheets.spreadsheets().values().update(
                    spreadsheetId=SPREADSHEET_ID, 
                    range=f"{DISTRIK_TAB_NAME}!A1", 
                    valueInputOption="USER_ENTERED", 
                    body={"values": [[d] for d in default_d]}
                ).execute()
                return default_d
        except Exception:
            pass

    if os.path.exists(DISTRIK_FILE):
        try:
            with open(DISTRIK_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and data:
                    return data
        except Exception:
            pass
            
    return default_d

def save_distrik(distrik_list):
    distrik_list = list(dict.fromkeys([d.strip() for d in distrik_list if str(d).strip()]))
    try:
        with open(DISTRIK_FILE, "w", encoding="utf-8") as f:
            json.dump(distrik_list, f, ensure_ascii=False, indent=4)
    except Exception:
        pass
        
    if service_sheets and SPREADSHEET_ID:
        try:
            sheet_metadata = service_sheets.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
            sheets = sheet_metadata.get('sheets', '')
            sheet_names = [s['properties']['title'] for s in sheets]
            
            if DISTRIK_TAB_NAME not in sheet_names:
                service_sheets.spreadsheets().batchUpdate(
                    spreadsheetId=SPREADSHEET_ID, 
                    body={"requests": [{"addSheet": {"properties": {"title": DISTRIK_TAB_NAME}}}]}
                ).execute()
            else:
                service_sheets.spreadsheets().values().clear(
                    spreadsheetId=SPREADSHEET_ID,
                    range=f"{DISTRIK_TAB_NAME}!A1:A1000"
                ).execute()
            
            body = {"values": [[d] for d in distrik_list]}
            service_sheets.spreadsheets().values().update(
                spreadsheetId=SPREADSHEET_ID, 
                range=f"{DISTRIK_TAB_NAME}!A1", 
                valueInputOption="USER_ENTERED", 
                body=body
            ).execute()
        except Exception:
            pass

if "db_distrik" not in st.session_state:
    st.session_state.db_distrik = load_distrik()

def format_tgl_inggris(dt: date):
    day = dt.day
    if 11 <= day <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{dt.strftime('%B')} {day}{suffix} {dt.year}"

PESERTA_LOCAL_DB = "peserta_loa_db.json"

def load_local_db():
    if os.path.exists(PESERTA_LOCAL_DB):
        try:
            with open(PESERTA_LOCAL_DB, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []

def save_local_db(data_list):
    try:
        with open(PESERTA_LOCAL_DB, "w", encoding="utf-8") as f:
            json.dump(data_list, f, ensure_ascii=False, indent=4)
    except:
        pass

def load_data_peserta():
    if "local_peserta_loa" not in st.session_state: 
        st.session_state.local_peserta_loa = load_local_db()
        
    if service_sheets and SPREADSHEET_ID:
        try:
            # SUDAH DIKUNCI MATI HANYA BOLEH BACA DARI TAB_NAME ("DataPesertaLoA")
            r = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_ID, range=f"{TAB_NAME}!A1:V").execute()
            v = r.get("values", [])
            
            df = pd.DataFrame(columns=SHEET_COLUMNS)
            if v and len(v) > 1:
                h = v[0]
                c_r = [row + [""] * (len(h) - len(row)) for row in v[1:]]
                df = pd.DataFrame(c_r, columns=h)
                for col in SHEET_COLUMNS:
                    if col not in df.columns: df[col] = ""
            return df
        except Exception:
            pass 
            
    if not st.session_state.local_peserta_loa:
        st.session_state.local_peserta_loa = load_local_db()
    
    if st.session_state.local_peserta_loa:
        df = pd.DataFrame(st.session_state.local_peserta_loa)
        for col in SHEET_COLUMNS:
            if col not in df.columns: df[col] = ""
        return df
        
    return pd.DataFrame(columns=SHEET_COLUMNS)

# =========================================================
# 🔴 PORTAL VERIFIKASI QR CODE KHUSUS LoA 
# =========================================================
query_params = st.query_params
if "loa" in query_params:
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"] {display: none !important;}
        [data-testid="stToolbar"] {display: none !important;}
        [data-testid="stDecoration"] {display: none !important;}
        footer {display: none !important;}
        </style>
        """, unsafe_allow_html=True
    )
    
    loa_query = str(query_params["loa"]).strip()
    df_verif = load_data_peserta()
    matched = pd.DataFrame()
    
    if not df_verif.empty:
        matched = df_verif[
            (df_verif['no_loa_sj'].astype(str).str.strip() == loa_query) | 
            (df_verif['no_loa_in'].astype(str).str.strip() == loa_query)
        ]
        
    col_vlogo1, col_vtitle, col_vlogo2 = st.columns([1.5, 5, 1.5])
    with col_vlogo1:
        if os.path.exists("logo_sriwijaya.png"): st.image("logo_sriwijaya.png", use_container_width=True)
    with col_vtitle:
        st.markdown(
            """
            <div style="text-align: center; padding: 10px 0;">
                <h2 style="color: #0E3B68; margin-bottom: 0px;">✈️ Portal Verifikasi LoA</h2>
                <h5 style="color: #6C757D; margin-top: 5px;">Sriwijaya Air & NAM Air Cargo</h5>
            </div>
            """, unsafe_allow_html=True
        )
    with col_vlogo2:
        if os.path.exists("logo_namair.png"): st.image("logo_namair.png", use_container_width=True)

    st.markdown("<hr style='border: 1px solid #E0E0E0;'>", unsafe_allow_html=True)

    if not matched.empty:
        rec = matched.iloc[0]
        
        try:
            valid_dt = datetime.strptime(str(rec["loa_valid_until"]).strip(), "%Y-%m-%d").date()
            if valid_dt >= date.today():
                st.success("✅ **SURAT KUASA (LoA) RESMI TERVERIFIKASI & AKTIF**")
            else:
                st.error("❌ **SURAT KUASA (LoA) INI TELAH KEDALUWARSA (EXPIRED)**")
        except:
            st.warning("⚠️ Status masa berlaku LoA tidak terdeteksi.")
        
        col_v1, col_v2 = st.columns(2)
        with col_v1:
            st.markdown(f"**Nama Petugas:** {rec['nama']}")
            st.markdown(f"**NIK / Employee ID:** {rec['nik_emp']}")
            st.markdown(f"**Perusahaan:** {rec['perusahaan']}")
            st.markdown(f"**Jabatan:** {rec['jabatan']}")
        with col_v2:
            st.markdown(f"**Role DG:** `{rec['role']}`")
            st.markdown(f"**Distrik Penugasan:** {rec['distrik']}")
            st.markdown(f"**Masa Berlaku LoA (Valid Until):** `{rec['loa_valid_until']}`")
            st.markdown(f"**No. LoA Terscan:** `{loa_query}`")

        foto_url = str(rec.get("url_foto", "")).strip()
        nomor = str(rec.get("nomor_induk", ""))
        foto_bytes, _ = get_file_bytes_anywhere(foto_url, f"uploads/FOTO_{nomor}*")
        if foto_bytes:
            st.image(foto_bytes, caption=f"Foto {rec['nama']}", width=150)
            
    else:
        st.error("❌ **DATA LoA TIDAK DITEMUKAN!**")
        st.warning(f"Nomor LoA '{loa_query}' tidak terdaftar pada sistem database resmi Sriwijaya Air & NAM Air Cargo.")
        
    st.stop()


def save_new_peserta(d):
    if service_sheets and SPREADSHEET_ID:
        try:
            rv = [str(d.get(c, ""))[:49000] for c in SHEET_COLUMNS]
            # SUDAH DIKUNCI MATI HANYA BOLEH MENYIMPAN KE TAB_NAME ("DataPesertaLoA")
            service_sheets.spreadsheets().values().append(
                spreadsheetId=SPREADSHEET_ID,
                range=f"{TAB_NAME}!A1",
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body={"values": [rv]}
            ).execute()
        except Exception as e:
            st.error(f"⚠️ Gagal menyimpan langsung ke Google Sheets: {e}")
            return False
            
    if "local_peserta_loa" not in st.session_state: 
        st.session_state.local_peserta_loa = load_local_db()
    st.session_state.local_peserta_loa.append(d)
    save_local_db(st.session_state.local_peserta_loa)
    return True

def update_peserta(no_id, uf):
    if "local_peserta_loa" in st.session_state:
        for p in st.session_state.local_peserta_loa:
            if str(p.get("nomor_induk", "")).strip() == str(no_id).strip(): p.update(uf)
    if not service_sheets or not SPREADSHEET_ID: return True
    try:
        r = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_ID, range=f"{TAB_NAME}!A1:V").execute()
        v = r.get("values", [])
        if not v: return False
        h = v[0]
        ri = -1
        for i, row in enumerate(v):
            if row and str(row[0]).strip() == str(no_id).strip(): ri = i + 1; break
        if ri != -1:
            for fd, val in uf.items():
                if fd not in h:
                    h.append(fd)
                    try:
                        c_idx = len(h) - 1
                        cl_new = chr(ord('A') + c_idx)
                        service_sheets.spreadsheets().values().update(spreadsheetId=SPREADSHEET_ID, range=f"{TAB_NAME}!{cl_new}1", valueInputOption="USER_ENTERED", body={"values": [[fd]]}).execute()
                    except: pass
                if fd in h:
                    cl = chr(ord('A') + h.index(fd))
                    service_sheets.spreadsheets().values().update(spreadsheetId=SPREADSHEET_ID, range=f"{TAB_NAME}!{cl}{ri}", valueInputOption="USER_ENTERED", body={"values": [[str(val)[:49000]]]}).execute()
            return True
        return False
    except: return False

def delete_peserta_trial(no_id):
    success_local = False
    success_cloud = False
    
    # PERBAIKAN: Selalu bersihkan data Zombie dari JSON lokal terlebih dahulu
    if "local_peserta_loa" in st.session_state:
        awal = len(st.session_state.local_peserta_loa)
        st.session_state.local_peserta_loa = [p for p in st.session_state.local_peserta_loa if str(p.get("nomor_induk", "")).strip() != str(no_id).strip()]
        if len(st.session_state.local_peserta_loa) < awal:
            save_local_db(st.session_state.local_peserta_loa)
            success_local = True

    if not service_sheets or not SPREADSHEET_ID: 
        return success_local
        
    try:
        r = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_ID, range=f"{TAB_NAME}!A1:V").execute()
        v = r.get("values", [])
        if not v: 
            return success_local
        ri = -1
        for i, row in enumerate(v):
            if row and str(row[0]).strip() == str(no_id).strip(): ri = i + 1; break
            
        if ri != -1:
            sm = service_sheets.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
            sid = next((s["properties"]["sheetId"] for s in sm.get("sheets", []) if s["properties"]["title"] == TAB_NAME), None)
            
            if sid is not None:
                service_sheets.spreadsheets().batchUpdate(spreadsheetId=SPREADSHEET_ID, body={"requests": [{"deleteDimension": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": ri - 1, "endIndex": ri}}}]}).execute()
                success_cloud = True
                
        return success_local or success_cloud
    except Exception: 
        return success_local

def generate_nomor_induk(df_all):
    prefix = f"LOA{date.today().strftime('%m%y')}"
    if df_all.empty or "nomor_induk" not in df_all.columns: return f"{prefix}0001"
    ex = df_all[df_all["nomor_induk"].astype(str).str.startswith(prefix, na=False)]["nomor_induk"].tolist()
    if not ex: return f"{prefix}0001"
    nums = [int(str(x).replace(prefix, "")) for x in ex if str(x).replace(prefix, "").isdigit()]
    return f"{prefix}{(max(nums) if nums else 0) + 1:04d}"

def generate_nomor_loa(df_all, carrier):
    today = date.today()
    romawi = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII"}.get(today.month, "I")
    cn = "no_loa_in" if carrier == "IN" else "no_loa_sj"
    ct = "IN-CGO" if carrier == "IN" else "SJ-CGO"
    cl = 1
    if not df_all.empty and cn in df_all.columns:
        vl = df_all[df_all[cn].notna() & (df_all[cn].astype(str).str.strip() != "")][cn].tolist()
        cl = len(vl) + 1
    return f"{cl:04d}/LOA/{ct}/{romawi}/{today.year}"

# ---------------------------------------------------------
# GENERATOR LIVE PDF TAMPING OVERLAY & QR CODE
# ---------------------------------------------------------
def create_pdf_loa(template_path, p, carrier, valid_date_fmt, tgl_terbit_fmt):
    try:
        existing_pdf = PdfReader(open(template_path, "rb"))
        page = existing_pdf.pages[0]
        orig_w = float(page.mediabox.width)
        orig_h = float(page.mediabox.height)
    except Exception:
        return None

    a4_w, a4_h = landscape(A4)
    scale_x = a4_w / orig_w
    scale_y = a4_h / orig_h
    
    try:
        op = Transformation().scale(sx=scale_x, sy=scale_y)
        page.add_transformation(op)
        page.mediabox.upper_right = (a4_w, a4_h)
    except Exception:
        pass 

    packet = io.BytesIO()
    can = canvas.Canvas(packet, pagesize=(a4_w, a4_h))
    
    no_loa = p.get('no_loa_sj', '-') if carrier == "SJ" else p.get('no_loa_in', '-')
    role_str = str(p.get('role', '-')).upper()
    
    can.setFillColorRGB(0, 0, 0)
    
    font_utama = "Times-Bold"
    try:
        if os.path.exists("Alice-Bold.ttf"):
            pdfmetrics.registerFont(TTFont('Alice-Bold', 'Alice-Bold.ttf'))
            font_utama = "Alice-Bold"
    except Exception:
        pass
        
    font_tgl = "Helvetica-Bold" 
    try:
        if os.path.exists("OpenSauce-SemiBold.ttf"):
            pdfmetrics.registerFont(TTFont('OpenSauce-SemiBold', 'OpenSauce-SemiBold.ttf'))
            font_tgl = "OpenSauce-SemiBold"
    except Exception:
        pass

    foto_url = str(p.get("url_foto", "")).strip()
    nomor = str(p.get("nomor_induk", ""))
    
    foto_x = a4_w * 0.05
    foto_y = a4_h * 0.28
    foto_w = a4_w * 0.19
    foto_h = a4_h * 0.36
    
    # Ambil foto dari lokal atau otomatis tarik dari Google Drive via API
    foto_bytes, _ = get_file_bytes_anywhere(foto_url, f"uploads/FOTO_{nomor}*")
    if foto_bytes:
        try:
            can.drawImage(ImageReader(io.BytesIO(foto_bytes)), foto_x, foto_y, width=foto_w, height=foto_h)
        except Exception:
            pass

    can.setFont(font_utama, 14) 
    can.drawCentredString(a4_w * 0.62, a4_h * 0.84, f"{no_loa}")
    
    data_x = a4_w * 0.44 
    can.setFont(font_utama, 18) 
    can.drawString(data_x, a4_h * 0.675, f"{p.get('nama', '-')}")
    can.drawString(data_x, a4_h * 0.630, f"{p.get('nik_emp', '-')}")
    can.drawString(data_x, a4_h * 0.585, f"{p.get('jabatan', '-')}")
    can.drawString(data_x, a4_h * 0.540, f"{p.get('perusahaan', '-')}")
    
    can.setFont(font_utama, 26)
    can.setFillColorRGB(0, 0, 0)
    can.drawCentredString(a4_w * 0.55, a4_h * 0.425, f"{role_str}")
    
    can.setFillColorRGB(0, 0, 0)
    can.setFont(font_utama, 18)
    can.drawCentredString(a4_w * 0.14, a4_h * 0.13, f"{valid_date_fmt}")
    
    can.setFont(font_tgl, 12) 
    can.drawCentredString(a4_w * 0.76, a4_h * 0.315, f"Tangerang, {tgl_terbit_fmt}")
    
    verify_url = f"https://sjnam-cargo.streamlit.app/Letter_of_Authorization?loa={no_loa}"
    try:
        qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=4, border=2) 
        qr.add_data(verify_url)
        qr.make(fit=True)
        
        qr_img = qr.make_image(fill_color="black", back_color="white").convert('RGB')
        qr_bytes = io.BytesIO()
        qr_img.save(qr_bytes, format="PNG")
        qr_bytes.seek(0)
        
        qr_size = a4_w * 0.11 
        qr_x = (a4_w * 0.76) - (qr_size / 2) 
        qr_y = a4_h * 0.14 
        # PERBAIKAN: Hapus warna putih dari latar belakang QR Code (Masking RGB Transparan)
        can.drawImage(ImageReader(qr_bytes), qr_x, qr_y, width=qr_size, height=qr_size, mask=[250, 255, 250, 255, 250, 255])
    except Exception: pass
        
    can.save()
    packet.seek(0)
    overlay_pdf = PdfReader(packet)
    page.merge_page(overlay_pdf.pages[0])

    try:
        output = PdfWriter()
        output.add_page(page)
        final_pdf = io.BytesIO()
        output.write(final_pdf)
        return final_pdf.getvalue()
    except Exception: return None

# ---------------------------------------------------------
# GENERATOR HASIL UJIAN PDF
# ---------------------------------------------------------
def create_exam_result_pdf(p, answers_dict):
    packet = io.BytesIO()
    can = canvas.Canvas(packet, pagesize=A4)
    a4_w, a4_h = A4
    
    y = a4_h - 50
    can.setFont("Helvetica-Bold", 16)
    can.drawCentredString(a4_w/2, y, "LEMBAR HASIL UJIAN KOMPETENSI LOA")
    y -= 30
    
    can.setFont("Helvetica", 11)
    can.drawString(50, y, f"Nama       : {p.get('nama', '-')}")
    can.drawString(320, y, f"Nilai   : {p.get('nilai', '0')}/100")
    y -= 20
    can.drawString(50, y, f"NIK        : {p.get('nik_emp', '-')}")
    can.drawString(320, y, f"Status  : {p.get('status_ujian', '-')}")
    y -= 20
    can.drawString(50, y, f"Perusahaan : {p.get('perusahaan', '-')}")
    can.drawString(320, y, f"Tanggal : {p.get('tgl_ujian', '-')}")
    y -= 20
    can.drawString(50, y, f"Distrik    : {p.get('distrik', '-')}")
    
    y -= 20
    can.setLineWidth(1)
    can.line(50, y, a4_w - 50, y)
    y -= 20
    
    if not answers_dict:
        can.drawString(50, y, "Data rincian jawaban tidak tersedia (peserta ujian versi lama).")
        can.save()
        packet.seek(0)
        return packet.getvalue()
        
    for q in SOAL_UJIAN_RESMI:
        if y < 80:
            can.showPage()
            y = a4_h - 50
            
        can.setFont("Helvetica-Bold", 10)
        wrapped_q = textwrap.wrap(f"{q['no']}. {q['q']}", width=80)
        for line in wrapped_q:
            can.drawString(50, y, line)
            y -= 15
            
        user_ans = str(answers_dict.get(str(q['no']), answers_dict.get(q['no'], "-")))
        correct_ans = q['a']
        
        can.setFont("Helvetica", 10)
        if user_ans == correct_ans:
            can.setFillColorRGB(0, 0.5, 0)
            can.drawString(60, y, f"Jawaban Peserta: {user_ans} (BENAR)")
        else:
            can.setFillColorRGB(0.8, 0, 0)
            can.drawString(60, y, f"Jawaban Peserta: {user_ans} (SALAH)")
            y -= 15
            can.setFillColorRGB(0, 0, 0)
            can.drawString(60, y, f"Kunci Jawaban  : {correct_ans}")
            
        can.setFillColorRGB(0, 0, 0)
        y -= 25
        
    can.save()
    packet.seek(0)
    return packet.getvalue()


SOAL_UJIAN_RESMI = [
    {"no": 1, "q": "Klasifikasi Dangerous Goods dibagi menjadi?", "options": ["a) 1 class", "b) 7 Class", "c) 9 Class", "d) 8 Class"], "a": "c) 9 Class"},
    {"no": 2, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-1 (Explosive)?", "options": ["a) Natrium Klorida", "b) Bomb, Amunisi & Kembang Api", "c) Magnet", "d) Asam Sulfat"], "a": "b) Bomb, Amunisi & Kembang Api"},
    {"no": 3, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-2 (Gases)?", "options": ["a) Gas Oksigen", "b) Bensin", "c) Alkohol", "d) Parfum"], "a": "a) Gas Oksigen"},
    {"no": 4, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-3 (Flammable Liquid)?", "options": ["a) Gas Oksigen", "b) Bensin", "c) Air Aki", "d) Gas karbondioksida"], "a": "b) Bensin"},
    {"no": 5, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-4 (Flammable Solid)?", "options": ["a) Gas Oksigen", "b) Aceton", "c) Sulfur, logam alkali", "d) Gas karbondioksida"], "a": "c) Sulfur, logam alkali"},
    {"no": 6, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-5 (Oxidizing Substances & Organic peroxide)?", "options": ["a) Hidrogen peroksida", "b) Oksigen Generator", "c) Jawaban a & b (benar)", "d) Gas karbondioksida"], "a": "c) Jawaban a & b (benar)"},
    {"no": 7, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-6 (Toxic & Infectious Substances)?", "options": ["a) Sianida", "b) Bensin", "c) Sampel virus", "d) Jawaban a & c (benar)"], "a": "d) Jawaban a & c (benar)"},
    {"no": 8, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-7 (Radioaktive Material)?", "options": ["a) Natrium Benzoat", "b) Uranium", "c) Aluminium", "d) Lithium"], "a": "b) Uranium"},
    {"no": 9, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-8 (Corrosive)?", "options": ["a) Kalsium", "b) Plutonium", "c) Asam sulfat", "d) Lithium"], "a": "c) Asam sulfat"},
    {"no": 10, "q": "Manakah zat/artikel di bawah ini yang termasuk dalam kategori DG Class-9 (Miscellaneous Material)?", "options": ["a) Magnet Material", "b) Jawaban a & d (benar)", "c) Air Aki", "d) Lithium Battery"], "a": "b) Jawaban a & d (benar)"},
    {"no": 11, "q": "Dangerous Goods Class 6 (Toxic & Infectious Substances) terbagi menjadi sub divisi?", "options": ["a) 6.1, 6.2", "b) 6.1, 6.2, 6.3", "c) 6.1", "d) 6.1, 6.2, 6.3, 6.4"], "a": "a) 6.1, 6.2"},
    {"no": 12, "q": "Dangerous Goods Class 5 (Oxidizing Substances & Organic Peroxide) terbagi menjadi sub divisi?", "options": ["a) 5.1", "b) 5.1, 5.2, 5.3, 5.4", "c) 5.1, 5.2", "d) 5.1, 5.2, 5.3"], "a": "c) 5.1, 5.2"},
    {"no": 13, "q": "Dangerous Goods Class 4 (Flammable Solid) terbagi menjadi sub divisi?", "options": ["a) 4.1, 4.2, 4.3, 4.4, 4.5", "b) 4.1", "c) 4.1, 4.2, 4.3", "d) 4.1, 4.2"], "a": "c) 4.1, 4.2, 4.3"},
    {"no": 14, "q": "Dangerous Goods Class 2 (Gases) terbagi menjadi sub divisi?", "options": ["a) 2.1, 2.2, 2.3", "b) 2.1, 2.2", "c) 2.1, 2.2, 2.3, 2.4, 2.5", "d) 2.1"], "a": "a) 2.1, 2.2, 2.3"},
    {"no": 15, "q": "Packing Group I dengan kode (X) menandakan tingkat bahaya?", "options": ["a) Medium Danger", "b) High Danger", "c) Low Danger", "d) Small Danger"], "a": "b) High Danger"},
    {"no": 16, "q": "Packing Group II dengan kode (Y) menandakan tingkat bahaya?", "options": ["a) High Danger", "b) Low Danger", "c) Small Danger", "d) Medium Danger"], "a": "d) Medium Danger"},
    {"no": 17, "q": "Packing Group III dengan kode (Z) menandakan tingkat bahaya?", "options": ["a) High Danger", "b) Medium Danger", "c) Low Danger", "d) Small Danger"], "a": "c) Low Danger"},
    {"no": 18, "q": "MSDS adalah lembar petunjuk yang berisikan informasi dari sebuah bahan/produk meliputi sifat kimiawi, jenis bahaya yang ditimbulkan, cara penanganan serta tindakan khusus dalam keadaan darurat. MSDS adalah singkatan dari?", "options": ["a) Material Security Data Safety", "b) Material Safety Data Security", "c) Material Safety Data Sheet", "d) Material Sheet Data Safety"], "a": "c) Material Safety Data Sheet"},
    {"no": 19, "q": "Yang dimaksud dengan Limitasi Dangerous Goods kategori Forbidden/Dilarang adalah:", "options": ["a) Artikel/Zat yang tidak boleh diangkut pada penerbangan dalam keadaan dan kondisi apapun.", "b) Artikel/zat yang diangkut pada penerbangan normal dalam kemasan tertentu.", "c) Artikel/zat yang diangkut pada penerbangan dalam kondisi tertentu.", "d) Artikel/zat yang diangkut pada penerbangan dengan Batasan tertentu."], "a": "a) Artikel/Zat yang tidak boleh diangkut pada penerbangan dalam keadaan dan kondisi apapun."},
    {"no": 20, "q": "Dangerous Goods dikelompokkan pada Group Pengepakan (Packing Group) yang relevan berdasarkan tingkat bahayanya yang terbagi menjadi berapa kelompok packing group?", "options": ["a) 2 Packing Group", "b) 1 Packing Group", "c) 3 Packing Group", "d) 4 Packing Group"], "a": "c) 3 Packing Group"},
    {"no": 21, "q": "Tindakan apa yang harus dilakukan ketika terjadi insiden kebocoran DG Class 3?", "options": ["a) Padamkan api menggunakan air", "b) Taburkan pasir / serbuk kayu pada tampakan TUMPAHAN", "c) Cegah semua sumber api", "d) b dan c benar"], "a": "d) b dan c benar"},
    {"no": 22, "q": "Tindakan apa yang harus dilakukan ketika terjadi insiden paket yang mengandung baterai lithium mengeluarkan asap?", "options": ["a) Berada diposisi menghadap arah angin", "b) Berada diposisi berlawanan arah angin", "c) b dan d benar", "d) Hubungi PKP-PK"], "a": "c) b dan d benar"},
    {"no": 23, "q": "Pilih pernyataan yang benar bagi penumpang yang ingin membawa Smart Baggage (removable batteries)?", "options": ["a) Baterai harus dilepas dan dibawa ke dalam kabin", "b) Hanya boleh dibawa apabila dalam keadaan kosong", "c) Harus masuk bagasi kabin"], "a": "a) Baterai harus dilepas dan dibawa ke dalam kabin"},
    {"no": 24, "q": "Manakah dari kelas barang berbahaya (Dangerous Goods) berikut yang secara tegas dinyatakan tidak diangkut oleh Sriwijaya Air?", "options": ["a) Class 2.1", "b) Class 6.2", "c) Class 7", "d) Class 8"], "a": "c) Class 7"},
    {"no": 25, "q": "Tempat penyimpanan yang benar untuk 'small cigarette lighter' selama penerbangan adalah..", "options": ["a) Saku celana", "b) Saku jaket", "c) Bagasi kabin", "d) a dan b benar"], "a": "d) a dan b benar"}
]

st.sidebar.markdown("---")
st.sidebar.markdown("### **MODUL LOA DG**")

if "is_admin" not in st.session_state: st.session_state.is_admin = False

if not st.session_state.is_admin:
    menu_options = ["1. Submit Data LoA (Publik)", "3. Ujian Penilaian Kompetensi LoA (Publik)", "🔑 Akses Admin"]
else:
    menu_options = ["1. Submit Data LoA (Publik)", "2. Verifikasi Data Peserta (Admin)", "3. Ujian Penilaian Kompetensi LoA (Publik)", "4. Laporan Evaluasi Assessment", "5. Dashboard Admin & Records (Reminder)", "6. Master Distrik & Jadwal Recurrent", "🚪 Keluar Admin"]

sub_menu = st.sidebar.radio("Alur Proses LoA:", menu_options)

if sub_menu == "🔑 Akses Admin":
    st.title("Akses Khusus Admin")
    st.info("Menu Verifikasi, Laporan, Dashboard, dan Master Distrik hanya untuk Administrator.")
    admin_pin = st.text_input("Masukkan PIN Admin:", type="password")
    if st.button("Login Admin"):
        if admin_pin == "Indomiesoto1":
            st.session_state.is_admin = True
            st.success("Berhasil login sebagai Admin!")
            st.rerun()
        else: st.error("PIN Admin salah!")
    st.stop()

if sub_menu == "🚪 Keluar Admin":
    st.session_state.is_admin = False
    st.success("Berhasil keluar dari mode Admin.")
    st.rerun()

df_all = load_data_peserta()

if sub_menu == "1. Submit Data LoA (Publik)":
    st.title("Tahap 1: Pengajuan Data Diri & Dokumen Persyaratan LoA")
    st.caption("Pendaftaran Personil Shipper, Regulated Agent, Warehouse, dan Ground Handling")
    with st.form("form_registrasi_loa", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            nama = st.text_input("Nama Lengkap (Sesuai KTP / Lisensi):")
            nik_emp = st.text_input("NIK Employee ID / ID Karyawan:")
            jabatan = st.text_input("Job Title / Jabatan:")
            kategori = st.selectbox("Kategori Instansi Personil:", ["--pilih kategori--", "Shipper", "Regulated Agent", "Warehouse", "Ground Handling"], index=0)
            role_dg = st.selectbox("Pilihan Role / Tugas Penanganan DG:", ["--pilih role--", "Packer", "Acceptance", "Cargo Loader", "Load Master"], index=0)
            perusahaan = st.text_input("Nama Perusahaan / Company:")
        with c2:
            no_hp = st.text_input("Nomor Handphone / WA Aktif:")
            distrik = st.selectbox("Distrik / Stasiun Penugasan:", ["--pilih distrik--"] + st.session_state.db_distrik, index=0)
            exp_dg_cert = st.date_input("Masa Berlaku Lisensi/Sertifikat DG Saat Ini:", value=None)
            foto_merah = st.file_uploader("Upload Foto Diri (Wajib Background Merah):", type=["jpg", "png", "jpeg"])
            foto_cert = st.file_uploader("Upload Scan Sertifikat DG / DG Awareness Valid:", type=["jpg", "png", "pdf"])

        btn_submit = st.form_submit_button("Submit Data Permohonan LoA")
        if btn_submit:
            if distrik == "--pilih distrik--" or kategori == "--pilih kategori--" or role_dg == "--pilih role--" or not exp_dg_cert: st.error("Harap pilih Distrik, Kategori, Role, dan Masa Berlaku Lisensi dengan benar!")
            elif not (nama and nik_emp and jabatan and perusahaan and no_hp and foto_merah and foto_cert): st.error("Semua kolom isian formulir wajib diisi!")
            elif not df_all.empty and "nik_emp" in df_all.columns and nik_emp in df_all["nik_emp"].astype(str).values: st.warning("NIK ini sudah terdaftar!")
            else:
                nomor_induk = generate_nomor_induk(df_all)
                with st.spinner("Mengunggah foto & sertifikat ke Google Drive serta menyimpan data..."):
                    ext_foto = os.path.splitext(foto_merah.name)[1] or ".png"
                    ext_cert = os.path.splitext(foto_cert.name)[1] or ".pdf"
                    url_foto = upload_file_handler(foto_merah, FOLDER_FOTO_ID, f"FOTO_{nomor_induk}_{nama}{ext_foto}")
                    url_license = upload_file_handler(foto_cert, FOLDER_LICENSE_ID, f"CERT_{nomor_induk}_{nama}{ext_cert}")
                    record_baru = {"nomor_induk": nomor_induk, "nama": nama, "nik_emp": nik_emp, "jabatan": jabatan, "kategori": kategori, "role": role_dg, "perusahaan": perusahaan, "no_hp": no_hp, "distrik": distrik, "exp_dg_cert": str(exp_dg_cert), "url_foto": url_foto, "url_license": url_license, "tgl_submit": str(date.today()), "status_verifikasi": "Pending", "catatan_admin": "", "status_ujian": "Belum Ujian", "nilai": 0, "tgl_ujian": "", "loa_valid_until": "", "no_loa_in": "", "no_loa_sj": "", "jawaban_ujian": ""}
                    if save_new_peserta(record_baru):
                        st.success("✅ Berkas berhasil terkirim!")
                        st.info(f"🎫 Nomor Induk Resmi Anda: **{nomor_induk}**. Harap dicatat!")
                        st.cache_data.clear()

elif sub_menu == "2. Verifikasi Data Peserta (Admin)":
    st.title("Tahap 2: Verifikasi Dokumen & Kualifikasi Peserta")
    if st.button("🔄 Sinkronkan Data Lokal ke Google Sheets"):
        local_data = load_local_db()
        if not local_data:
            st.warning("⚠️ Tidak ada data lokal di file `peserta_loa_db.json` untuk disinkronkan.")
        else:
            success_count = 0
            fail_count = 0
            existing_ids = df_all["nomor_induk"].astype(str).tolist() if not df_all.empty and "nomor_induk" in df_all.columns else []
            
            for p in local_data:
                no_induk = str(p.get("nomor_induk", "")).strip()
                if no_induk not in existing_ids:
                    if service_sheets and SPREADSHEET_ID:
                        try:
                            rv = [str(p.get(c, ""))[:49000] for c in SHEET_COLUMNS]
                            service_sheets.spreadsheets().values().append(
                                spreadsheetId=SPREADSHEET_ID,
                                range=f"{TAB_NAME}!A1",
                                valueInputOption="USER_ENTERED",
                                insertDataOption="INSERT_ROWS",
                                body={"values": [rv]}
                            ).execute()
                            success_count += 1
                        except Exception as e:
                            fail_count += 1
                            st.error(f"Gagal sync {no_induk}: {e}")
                    else:
                        fail_count += 1
                        st.error("Google Sheets Service tidak aktif / SPREADSHEET_ID kosong.")
            
            if success_count > 0:
                st.success(f"✅ Berhasil menyinkronkan {success_count} data ke Google Sheets!")
            if fail_count > 0:
                st.error(f"❌ Gagal menyinkronkan {fail_count} data.")
            st.cache_data.clear()
            time.sleep(2)
            st.rerun()

    df_pending = df_all[df_all["status_verifikasi"].astype(str).str.lower() == "pending"] if not df_all.empty and "status_verifikasi" in df_all.columns else pd.DataFrame()
    if df_pending.empty: st.info("Tidak ada berkas yang menunggu verifikasi saat ini.")
    else:
        for _, p in df_pending.iterrows():
            with st.expander(f"📌 {p['nomor_induk']} - {p['nama']}", expanded=True):
                col_info, col_act = st.columns([2, 1])
                with col_info:
                    st.write(f"**NIK:** {p['nik_emp']} | **Jabatan:** {p['jabatan']} | **Perusahaan:** {p['perusahaan']}")
                    st.write(f"**Role:** `{p['role']}` | **Distrik:** {p['distrik']} | **Sertifikat Expired:** {p['exp_dg_cert']}")
                with col_act:
                    catatan = st.text_input("Catatan Admin:", key=f"cat_{p['nomor_induk']}")
                    btn_a, btn_b = st.columns(2)
                    if btn_a.button("✅ Loloskan", key=f"pass_{p['nomor_induk']}"): update_peserta(p["nomor_induk"], {"status_verifikasi": "Approved", "catatan_admin": catatan}); st.rerun()
                    if btn_b.button("❌ Tolak", key=f"rej_{p['nomor_induk']}"): update_peserta(p["nomor_induk"], {"status_verifikasi": "Rejected", "catatan_admin": catatan}); st.rerun()
                
                foto_url = str(p.get("url_foto", "")).strip()
                lic_url = str(p.get("url_license", "")).strip()
                nomor = str(p.get("nomor_induk", ""))
                safe_nama_dl = "".join(c for c in str(p.get("nama", "Peserta")) if c.isalnum() or c in ("_", "-")).strip()

                col_doc1, col_doc2 = st.columns(2)
                with col_doc1:
                    foto_bytes, foto_fn = get_file_bytes_anywhere(foto_url, f"uploads/FOTO_{nomor}*")
                    if foto_bytes:
                        try:
                            st.image(foto_bytes, caption="Foto Peserta", width=150)
                        except Exception:
                            pass
                        dl_name_foto = foto_fn if (foto_fn and not foto_fn.startswith("drive_")) else f"FOTO_{nomor}_{safe_nama_dl}.png"
                        st.download_button(label="📥 Download Foto Peserta", data=foto_bytes, file_name=dl_name_foto, key=f"dl_foto_{nomor}")
                        if foto_url.startswith("http"):
                            st.markdown(f"🔗 [Buka Foto di Google Drive]({foto_url})")
                    elif foto_url.startswith("http"):
                        st.markdown(f"**Foto Peserta:** [Buka di Google Drive]({foto_url})")
                    else:
                        st.caption(f"Path Foto: `{foto_url}` (Tidak ditemukan di lokal)")

                with col_doc2:
                    lic_bytes, lic_fn = get_file_bytes_anywhere(lic_url, f"uploads/CERT_{nomor}*")
                    if lic_bytes:
                        dl_name_lic = lic_fn if (lic_fn and not lic_fn.startswith("drive_")) else f"CERT_{nomor}_{safe_nama_dl}.pdf"
                        st.download_button(label="📥 Download Sertifikat / Lisensi DG", data=lic_bytes, file_name=dl_name_lic, key=f"dl_cert_{nomor}")
                        if lic_url.startswith("http"):
                            st.markdown(f"🔗 [Buka Sertifikat di Google Drive]({lic_url})")
                    elif lic_url.startswith("http"):
                        st.markdown(f"**Sertifikat DG:** [Buka di Google Drive]({lic_url})")
                    else:
                        st.caption(f"Path Sertifikat: `{lic_url}` (Tidak ditemukan di lokal)")

elif sub_menu == "3. Ujian Penilaian Kompetensi LoA (Publik)":
    st.title("Tahap 3: Ujian Penilaian Kompetensi LoA")
    st.caption("Ujian kelulusan untuk penerbitan Letter of Authorization (LoA) secara otomatis.")
    login_id = st.text_input("Masukkan Nomor Induk Sistem Anda (Contoh: LOA12345678):").strip().upper()

    if login_id:
        if df_all.empty: st.warning("Belum ada data pendaftar dalam sistem.")
        else:
            p_row = df_all[df_all["nomor_induk"].astype(str).str.strip() == str(login_id)]
            if p_row.empty: st.error("Nomor Induk tidak ditemukan.")
            else:
                p = p_row.iloc[0].to_dict()
                st_verif = str(p.get("status_verifikasi", "")).strip().lower()

                if st_verif == "pending": st.warning("⏳ Pengajuan Anda masih dalam status 'Pending' verifikasi admin.")
                elif st_verif == "rejected": st.error(f"❌ Pengajuan Anda ditolak. Catatan: {p.get('catatan_admin', '-')}")
                elif st_verif == "approved":
                    if True: 
                        if str(p.get("status_ujian", "")).strip().lower() == "lulus":
                            st.markdown("---")
                            st.header("📄 Download Dokumen Letter of Authorization (LoA) Resmi")
                            
                            try: valid_date_fmt = datetime.strptime(str(p["loa_valid_until"]), "%Y-%m-%d").date().strftime("%d/%m/%Y")
                            except: valid_date_fmt = str(p.get("loa_valid_until", "-"))
                            try: tgl_terbit_fmt = format_tgl_inggris(datetime.strptime(str(p["tgl_ujian"]), "%Y-%m-%d").date() if p.get("tgl_ujian") else date.today())
                            except: tgl_terbit_fmt = format_tgl_inggris(date.today())

                            col_sj, col_in = st.columns(2)
                            with col_sj:
                                if os.path.exists("Template Letter of Authorization Sriwijaya Air.pdf"):
                                    pdf_sj_bytes = create_pdf_loa("Template Letter of Authorization Sriwijaya Air.pdf", p, "SJ", valid_date_fmt, tgl_terbit_fmt)
                                    if pdf_sj_bytes: st.download_button("📥 Download LoA Sriwijaya Air (PDF)", data=pdf_sj_bytes, file_name=f"LoA_Sriwijaya_{p.get('nik_emp')}.pdf", mime="application/pdf")
                                    else: st.error("Gagal melakukan stamp ke template PDF Sriwijaya.")
                                else: st.warning("File 'Template Letter of Authorization Sriwijaya Air.pdf' tidak ditemukan di direktori lokal.")

                            with col_in:
                                if os.path.exists("Template Letter of Authorization Nam Air.pdf"):
                                    pdf_in_bytes = create_pdf_loa("Template Letter of Authorization Nam Air.pdf", p, "IN", valid_date_fmt, tgl_terbit_fmt)
                                    if pdf_in_bytes: st.download_button("📥 Download LoA NAM Air (PDF)", data=pdf_in_bytes, file_name=f"LoA_NAM_{p.get('nik_emp')}.pdf", mime="application/pdf")
                                    else: st.error("Gagal melakukan stamp ke template PDF NAM Air.")
                                else: st.warning("File 'Template Letter of Authorization Nam Air.pdf' tidak ditemukan di direktori lokal.")
                        else:
                            st.write("Jawab 25 butir pertanyaan berikut dengan teliti. Passing Grade: **≥ 80 poin**.")
                            with st.form(f"form_exam_{p['nomor_induk']}", clear_on_submit=False):
                                answers = {}
                                for q_item in SOAL_UJIAN_RESMI:
                                    st.markdown(f"**Soal {q_item['no']}:** {q_item['q']}")
                                    answers[q_item['no']] = st.radio(
                                        f"Pilih jawaban untuk nomor {q_item['no']}:",
                                        options=q_item["options"],
                                        index=None,
                                        key=f"q_{login_id}_{q_item['no']}"
                                    )
                                    st.write("")
                                    
                                if st.form_submit_button("Submit Jawaban Ujian", type="primary"):
                                    unanswered = [q["no"] for q in SOAL_UJIAN_RESMI if answers[q["no"]] is None]
                                    if unanswered: st.error("Harap jawab semua soal!")
                                    else:
                                        skor_benar = sum(4 for q in SOAL_UJIAN_RESMI if answers[q["no"]] == q["a"])
                                        tgl_skrg = date.today()
                                        
                                        ans_json = json.dumps({str(k): str(v) for k, v in answers.items()})
                                        
                                        if skor_benar >= 80:
                                            update_peserta(login_id, {
                                                "status_ujian": "Lulus", 
                                                "nilai": skor_benar, 
                                                "tgl_ujian": str(tgl_skrg), 
                                                "loa_valid_until": str(tgl_skrg + relativedelta(months=24)), 
                                                "no_loa_in": generate_nomor_loa(df_all, "IN"), 
                                                "no_loa_sj": generate_nomor_loa(df_all, "SJ"),
                                                "jawaban_ujian": ans_json
                                            })
                                            st.success(f"🎉 LULUS! Nilai: {skor_benar}/100."); st.rerun()
                                        else:
                                            update_peserta(login_id, {
                                                "status_ujian": "Tidak Lulus", 
                                                "nilai": skor_benar, 
                                                "tgl_ujian": str(tgl_skrg),
                                                "jawaban_ujian": ans_json
                                            })
                                            st.error(f"Nilai Anda {skor_benar}/100 (Passing Grade: 80). Silakan ulangi ujian."); st.rerun()

elif sub_menu == "4. Laporan Evaluasi Assessment":
    st.title("Tahap 4: Laporan Evaluasi Assessment Personil LoA")
    if df_all.empty or "status_verifikasi" not in df_all.columns: st.info("Belum ada data peserta.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Personil", len(df_all))
        c2.metric("Lolos Verifikasi", len(df_all[df_all["status_verifikasi"].astype(str).str.lower() == "approved"]))
        c3.metric("Lulus Assessment", len(df_all[df_all["status_ujian"].astype(str).str.lower() == "lulus"]))
        c4.metric("Belum Lulus", len(df_all[df_all["status_ujian"].astype(str).str.lower() == "tidak lulus"]))

        av_cols = [c for c in ["nomor_induk", "nama", "nik_emp", "perusahaan", "kategori", "role", "distrik", "status_verifikasi", "nilai", "status_ujian", "loa_valid_until", "no_loa_in", "no_loa_sj"] if c in df_all.columns]
        st.dataframe(df_all[av_cols])
        
        col_dl1, col_dl2 = st.columns(2)
        with col_dl1:
            output_excel = io.BytesIO()
            with pd.ExcelWriter(output_excel, engine="openpyxl") as writer: df_all[av_cols].to_excel(writer, index=False, sheet_name="Laporan_LoA")
            st.download_button("📥 Ekspor Laporan .XLSX", data=output_excel.getvalue(), file_name="Laporan_Evaluasi_LoA.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        
        st.markdown("---")
        st.subheader("📦 Unduh Dokumen LoA per Distrik (ZIP)")
        st.caption("Unduh seluruh file PDF LoA (Sriwijaya Air & NAM Air) untuk semua personil yang Lulus di distrik tertentu.")
        
        selected_distrik_zip = st.selectbox("Pilih Distrik untuk Unduh LoA ZIP:", st.session_state.db_distrik, key="zip_distrik_sel")
        if st.button("🗂️ Generate & Download ZIP LoA Distrik"):
            import zipfile
            df_lulus_dist = df_all[(df_all["distrik"].astype(str).str.strip() == selected_distrik_zip.strip()) & (df_all["status_ujian"].astype(str).str.lower() == "lulus")]
            if df_lulus_dist.empty:
                st.warning(f"Tidak ada peserta yang berstatus 'Lulus' di distrik {selected_distrik_zip}.")
            else:
                zip_buffer = io.BytesIO()
                file_count = 0
                with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                    for _, p in df_lulus_dist.iterrows():
                        p_dict = p.to_dict()
                        try: valid_date_fmt = datetime.strptime(str(p_dict["loa_valid_until"]), "%Y-%m-%d").date().strftime("%d/%m/%Y")
                        except: valid_date_fmt = str(p_dict.get("loa_valid_until", "-"))
                        try: tgl_terbit_fmt = format_tgl_inggris(datetime.strptime(str(p_dict["tgl_ujian"]), "%Y-%m-%d").date() if p_dict.get("tgl_ujian") else date.today())
                        except: tgl_terbit_fmt = format_tgl_inggris(date.today())
                        safe_nama = "".join(c for c in str(p_dict.get('nama', 'Peserta')) if c.isalnum() or c in (' ', '_', '-')).strip()
                        nik = str(p_dict.get('nik_emp', ''))
                        if os.path.exists("Template Letter of Authorization Sriwijaya Air.pdf"):
                            pdf_sj = create_pdf_loa("Template Letter of Authorization Sriwijaya Air.pdf", p_dict, "SJ", valid_date_fmt, tgl_terbit_fmt)
                            if pdf_sj:
                                zip_file.writestr(f"Sriwijaya/LoA_Sriwijaya_{safe_nama}_{nik}.pdf", pdf_sj)
                                file_count += 1
                        if os.path.exists("Template Letter of Authorization Nam Air.pdf"):
                            pdf_in = create_pdf_loa("Template Letter of Authorization Nam Air.pdf", p_dict, "IN", valid_date_fmt, tgl_terbit_fmt)
                            if pdf_in:
                                zip_file.writestr(f"NAMAir/LoA_NAMAir_{safe_nama}_{nik}.pdf", pdf_in)
                                file_count += 1
                if file_count > 0:
                    zip_buffer.seek(0)
                    safe_dist_fn = selected_distrik_zip.replace(" - ", "_").replace(" ", "_")
                    st.success(f"✅ Berhasil mengemas {file_count} dokumen LoA dari distrik {selected_distrik_zip}!")
                    st.download_button(
                        label=f"📥 Download ZIP LoA ({selected_distrik_zip})",
                        data=zip_buffer.getvalue(),
                        file_name=f"LoA_Distrik_{safe_dist_fn}.zip",
                        mime="application/zip"
                    )
                else:
                    st.error("Gagal membuat arsip ZIP. Pastikan template PDF asli tersedia.")

        # =================================================================================
        # FITUR BARU: UNDUH LEMBAR HASIL UJIAN (PDF) PER DISTRIK
        # =================================================================================
        st.markdown("---")
        st.subheader("📑 Unduh Hasil Ujian & Lembar Jawaban (ZIP)")
        st.caption("Unduh PDF rincian jawaban soal (benar/salah) untuk semua personil yang sudah ujian di distrik tertentu.")
        
        selected_distrik_ujian = st.selectbox("Pilih Distrik untuk Unduh Lembar Ujian:", st.session_state.db_distrik, key="zip_ujian_sel")
        if st.button("🗂️ Generate & Download ZIP Lembar Ujian"):
            import zipfile
            df_ujian_dist = df_all[(df_all["distrik"].astype(str).str.strip() == selected_distrik_ujian.strip()) & (df_all["status_ujian"].astype(str).str.lower().isin(["lulus", "tidak lulus"]))]
            
            if df_ujian_dist.empty:
                st.warning(f"Tidak ada peserta yang sudah mengikuti ujian di distrik {selected_distrik_ujian}.")
            else:
                zip_buffer = io.BytesIO()
                file_count = 0
                with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                    for _, p in df_ujian_dist.iterrows():
                        p_dict = p.to_dict()
                        ans_str = p_dict.get("jawaban_ujian", "{}")
                        try:
                            ans_dict = json.loads(ans_str) if str(ans_str).strip() else {}
                        except:
                            ans_dict = {}
                            
                        pdf_ujian = create_exam_result_pdf(p_dict, ans_dict)
                        if pdf_ujian:
                            safe_nama = "".join(c for c in str(p_dict.get('nama', 'Peserta')) if c.isalnum() or c in (' ', '_', '-')).strip()
                            nik = str(p_dict.get('nik_emp', ''))
                            zip_file.writestr(f"Lembar_Ujian_{safe_nama}_{nik}.pdf", pdf_ujian)
                            file_count += 1
                            
                if file_count > 0:
                    zip_buffer.seek(0)
                    safe_dist_fn = selected_distrik_ujian.replace(" - ", "_").replace(" ", "_")
                    st.success(f"✅ Berhasil mengemas {file_count} dokumen Hasil Ujian dari distrik {selected_distrik_ujian}!")
                    st.download_button(
                        label=f"📥 Download ZIP Lembar Ujian ({selected_distrik_ujian})",
                        data=zip_buffer.getvalue(),
                        file_name=f"Hasil_Ujian_Distrik_{safe_dist_fn}.zip",
                        mime="application/zip"
                    )
                else:
                    st.error("Gagal membuat arsip ZIP. File PDF tidak dapat di-generate.")
        # =================================================================================

        st.markdown("---")
        st.subheader("🗑️ Hapus Data Trial")
        del_p = st.selectbox("Pilih Nomor Induk:", df_all["nomor_induk"].tolist(), key="del_p_sel")
        if st.button("🗑️ Hapus Permanen Data Peserta Ini"):
            if delete_peserta_trial(del_p): st.success("Data terhapus!"); st.cache_data.clear(); st.rerun()
            else: st.error("Gagal menghapus data.")

elif sub_menu == "5. Dashboard Admin & Records (Reminder)":
    st.title("Dashboard Admin & Records Monitoring")
    sel_dist = st.selectbox("🔍 Filter Data Distrik:", ["Semua Distrik"] + st.session_state.db_distrik)
    df_f = df_all[df_all["distrik"] == sel_dist] if sel_dist != "Semua Distrik" else df_all.copy()

    st.subheader("🔔 Peringatan Kedaluwarsa LoA (≤ 30 Hari)")
    rem_list = []
    if not df_f.empty and "loa_valid_until" in df_f.columns:
        for _, p in df_f[(df_f["status_ujian"].str.lower() == "lulus") & df_f["loa_valid_until"].notna()].iterrows():
            try:
                s_hari = (datetime.strptime(str(p["loa_valid_until"]).strip(), "%Y-%m-%d").date() - date.today()).days
                if s_hari <= 30: rem_list.append({"Nomor Induk": p.get("nomor_induk"), "Nama": p.get("nama"), "Distrik": p.get("distrik"), "Sisa Hari": f"{s_hari} hari" if s_hari >= 0 else "EXPIRED"})
            except: pass
    if rem_list: st.error(f"Perhatian: Ada {len(rem_list)} personil segera expired!"); st.dataframe(pd.DataFrame(rem_list))
    else: st.success("✅ Seluruh LoA personil dalam kondisi aman (> 30 hari).")

    st.markdown("---")
    st.subheader("Master Records (Status Valid/Expired)")
    if not df_f.empty:
        df_f["Status_LoA"] = ["Expired / Belum Terbit" if not str(r.get("loa_valid_until", "")).strip() else ("Valid" if datetime.strptime(str(r["loa_valid_until"]).strip(), "%Y-%m-%d").date() >= date.today() else "Expired") for _, r in df_f.iterrows()]
    st.dataframe(df_f)

elif sub_menu == "6. Master Distrik & Jadwal Recurrent":
    st.title("Master Distrik & Jadwal Recurrent")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("➕ Tambah Distrik Baru")
        with st.form("form_tambah"):
            n_dist = st.text_input("Nama Distrik (BPN - Balikpapan):").strip()
            if st.form_submit_button("Simpan Distrik") and n_dist:
                if n_dist not in st.session_state.db_distrik:
                    st.session_state.db_distrik.append(n_dist); save_distrik(st.session_state.db_distrik); st.rerun()
                else: st.warning("Distrik sudah ada.")
        st.subheader("Daftar Distrik:")
        for d in st.session_state.db_distrik: st.markdown(f"- ✈️ `{d}`")
        st.markdown("---")
        with st.form("form_hapus"):
            d_dist = st.selectbox("Hapus Distrik:", ["--pilih distrik--"] + st.session_state.db_distrik, index=0)
            if st.form_submit_button("Hapus"):
                if d_dist == "--pilih distrik--":
                    st.warning("Pilih distrik terlebih dahulu.")
                elif len(st.session_state.db_distrik) <= 1:
                    st.warning("Minimal harus ada 1 distrik.")
                else:
                    st.session_state.db_distrik.remove(d_dist)
                    save_distrik(st.session_state.db_distrik)
                    st.success(f"Distrik {d_dist} berhasil dihapus!")
                    st.rerun()

    with c2:
        st.subheader("📅 Jadwal Recurrent")
        if "db_jadwal_loa" not in st.session_state: st.session_state.db_jadwal_loa = [{"distrik": "CGK - Jakarta", "tanggal": "2026-11-20", "kuota": 30, "lokasi": "Soetta"}]
        st.dataframe(pd.DataFrame(st.session_state.db_jadwal_loa))
        with st.form("form_jadwal"):
            d_in = st.selectbox("Pilih Distrik:", st.session_state.db_distrik)
            t_in = st.date_input("Tanggal Pelaksanaan:", min_value=date.today())
            k_in = st.number_input("Kuota:", min_value=5, value=25)
            l_in = st.text_input("Lokasi:")
            if st.form_submit_button("Simpan Dialog"):
                pass
            if st.form_submit_button("Simpan Jadwal"):
                st.session_state.db_jadwal_loa.append({"distrik": d_in, "tanggal": str(t_in), "kuota": k_in, "lokasi": l_in}); st.rerun()
