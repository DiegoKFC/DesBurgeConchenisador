import math, time, os, threading
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageTk, ImageDraw, ImageFilter
import requests
import serial, serial.tools.list_ports

# --- Firmata / Arduino UNO (joysticks) ---
try:
    from pyfirmata import Arduino, util
except Exception:
    Arduino = None
    util = None

# ================= Configuración general =================
TIMEOUT = 1.5        # seg para peticiones HTTP
RATE_LIMIT_MS = 200  # mínimo entre envíos de comandos discretos
MAX_FAILS = 3        # errores consecutivos antes de marcar desconectado
ULTRA_POLL_MS = 200  # periodo de lectura de /distancia
# ===== CONFIGURACIÓN =====
IP_PICO = "192.168.100.20"  # Cambia por la IP que imprime tu Pico en el Serial Monitor
URL_PIR = f"http://{IP_PICO}/pir"  # Endpoint del sensor PIR
IP_PICO = "192.168.100.20"  # Cambia por la IP de tu Pico
URL_SENSOR = f"http://{IP_PICO}/ldr"  # Endpoint que devuelve el valor del LDR
ACTUALIZAR_MS = 500  # cada 0.5 segundos


# ----------------- Tema / Colores (ajustado a morado LED + cian) -----------------
SCALE          = 1.0
BG_APP         = "#0b0d10"   # fondo general muy oscuro
CARD_TOP       = "#0f1724"
CARD_BOT       = "#0b1220"
GRID_LINE      = "#263042"
PLANE_EDGE     = "#2b3342"
ACCENT_PURPLE  = "#7c3aed"   # morado LED
ACCENT_CYAN    = "#06b6d4"   # acento cian
TEXT_MAIN      = "#c7d2e6"
TEXT_DIM       = "#94a3b8"
OK_GREEN       = "#22c55e"
WARN_ORANGE    = "#f59e0b"
ERR_RED        = "#ef4444"

# Panel de control (izquierda)
CTRL_W, CTRL_H = int(300*SCALE), int(630*SCALE)

# Panel simulador (derecha)
PANEL_SIZE     = int(590*SCALE)
PLANE_MARGIN   = int(PANEL_SIZE*0.07)
PLANE_PERSPECT = 0.44
GRID_N         = 7



# Imagen inicial del carrito (puedes cambiarla)
IMG_PATH = r"C:\Users\DELL\Desktop\Phyton spyder\Imagenes\003b00113651179.602c33d010a11.png"
SPRITE_W = 160

# Rutas de íconos (si no existen, se dibujan placeholders)
ruta_flecha_arriba    = r"C:\Users\DELL\Desktop\Phyton spyder\Imagenes\Arribok.png"
ruta_flecha_abajo     = r"C:\Users\DELL\Desktop\Phyton spyder\Imagenes\Abajok.png"
ruta_flecha_derecha   = r"C:\Users\DELL\Desktop\Phyton spyder\Imagenes\Giro izquierdo.png"
ruta_flecha_izquierda = r"C:\Users\DELL\Desktop\Phyton spyder\Imagenes\Giro derecho.png"
ruta_detener          = r"C:\Users\DELL\Desktop\Phyton spyder\Imagenes\Altok.png"


# ----------------------------- Estado global -----------------------------
estado = {"conectado": False}
MODO_NORMAL = "Normal"
MODO_LR_FA  = "Left/Right = Adelante/Atrás"



# ----------------------------- Joystick (Arduino + Firmata) -----------------------------
USE_JOYSTICK = True             # habilita lectura del UNO
ARDUINO_PORT = 'COM11'          # <-- ajusta a tu puerto

JOY_MODE_ARCADE = "Arcade 1-stick (A0/A1)"    # X=A0 giro, Y=A1 avance
JOY_MODE_TANK   = "Tank 2-sticks (A1 & A2)"   # Y izq=A1, Y der=A2

JOY_POLL_MS = 50                # periodo de muestreo (ms)
JOY_DEAD    = 0.08              # zona muerta (0..1)
INV_X       = False             # invierte X (solo Arcade)
INV_Y       = True              # invierte Y (Arcade y Tank)
NEUTRAL_STOP = True             # manda /detener cuando el stick vuelve al centro

VEL_MIN = 120                   # PWM mínimo útil (0..255)
VEL_MAX = 240                   # PWM máximo (0..255)
VEL_STEP = 10                   # umbral de cambio para reenviar /velocidad
VEL_SEND_MS = 250               # periodo mínimo entre /velocidad


# ===================== Configuración Bluetooth =====================
BT_BAUDRATE = 9600
bt_serial = None

def listar_puertos():
    """Devuelve una lista de los puertos COM disponibles."""
    return [p.device for p in serial.tools.list_ports.comports()]

def conectar_bluetooth():
    """Conecta con el módulo HC-06 si el usuario no pone IP."""
    global bt_serial
    try:
        puertos = listar_puertos()
        if not puertos:
            messagebox.showerror("Bluetooth", "No se encontraron puertos COM disponibles.")
            return False

        # ventana emergente para elegir puerto
        win = tk.Toplevel(root)
        win.title("Seleccionar puerto Bluetooth")
        win.configure(bg=BG_APP)
        tk.Label(win, text="Selecciona el puerto del módulo HC-06:", fg=TEXT_MAIN, bg=BG_APP).pack(pady=5)
        lista = tk.Listbox(win, bg="#151a23", fg=TEXT_MAIN, width=25, height=len(puertos))
        for p in puertos: lista.insert(tk.END, p)
        lista.pack(padx=10, pady=5)
        res = {"sel": None}
        def elegir():
            sel = lista.get(tk.ACTIVE)
            res["sel"] = sel
            win.destroy()
        tk.Button(win, text="Conectar", command=elegir, bg=ACCENT_CYAN, fg="white").pack(pady=6)
        win.wait_window()
        if not res["sel"]:
            return False

        bt_serial = serial.Serial(res["sel"], BT_BAUDRATE, timeout=1)
        lbl_estado.config(text=f"Bluetooth conectado en {res['sel']}", fg=OK_GREEN)
        estado["conectado"] = True
        set_controles(True)
        return True

    except Exception as e:
        messagebox.showerror("Bluetooth", f"No se pudo conectar: {e}")
        return False

def desconectar_bluetooth():
    global bt_serial
    try:
        if bt_serial and bt_serial.is_open:
            bt_serial.close()
        lbl_estado.config(text="Bluetooth desconectado", fg=ERR_RED)
        estado["conectado"] = False
        set_controles(False)
    except Exception as e:
        messagebox.showerror("Bluetooth", f"Error al desconectar: {e}")

def enviar_bt(cmd):
    """Envía un comando al módulo Bluetooth si hay conexión activa."""
    global bt_serial
    if bt_serial and bt_serial.is_open:
        try:
            bt_serial.write((cmd + "\n").encode())
        except Exception as e:
            soft_warn(f"Error enviando Bluetooth: {e}")
    else:
        soft_warn("Bluetooth no conectado.")

# ----------------------------- Comunicación HTTP robusta -----------------------------
class CommandSender:
    """Rate-limit + coalescing + retries + 'Connection: close'."""
    def __init__(self, get_ip_callable, on_soft_error, on_hard_disconnect):
        self.get_ip = get_ip_callable
        self.on_soft_error = on_soft_error
        self.on_hard_disconnect = on_hard_disconnect
        self.lock = threading.Lock()
        self.pending = None
        self.inflight = False
        self.last_ts = 0
        self.fail_count = 0

    def queue(self, cmd):
        with self.lock:
            self.pending = cmd
        self._pump()

    def _pump(self):
        with self.lock:
            if self.inflight or self.pending is None:
                return
            now = time.time() * 1000
            wait_ms = max(0, RATE_LIMIT_MS - int(now - self.last_ts))

        if wait_ms > 0:
            root.after(wait_ms, self._pump)
            return

        def _send():
            with self.lock:
                if self.pending is None:
                    return
                cmd_local = self.pending
                self.pending = None
                self.inflight = True
            try:
                ip = self.get_ip().strip()
                if not ip:
                    raise RuntimeError("IP vacía")
                url = f"http://{ip}/{cmd_local}"
                r = requests.get(url, timeout=TIMEOUT,
                                 headers={"Connection":"close"},
                                 allow_redirects=False)
                if r.status_code == 200:
                    with self.lock:
                        self.fail_count = 0
                        self.last_ts = time.time() * 1000
                    # print(f"[OK] {cmd_local}")
                else:
                    # print(f"[HTTP {r.status_code}] {cmd_local}")
                    self._register_fail()
            except Exception as e:
                # print(f"[ERR] {cmd_local}: {e}")
                self._register_fail()
            finally:
                with self.lock:
                    self.inflight = False
            root.after(0, self._pump)

        threading.Thread(target=_send, daemon=True).start()

    def _register_fail(self):
        with self.lock:
            self.fail_count += 1
            fc = self.fail_count
        if fc < MAX_FAILS:
            self.on_soft_error(f"Intento fallido ({fc}/{MAX_FAILS}).")
        else:
            self.on_hard_disconnect("Múltiples fallos de envío.")

def set_controles(habilitar: bool):
    st = ("normal" if habilitar else "disabled")
    for b in botones_mov:
        b.config(state=st)

def on_conectado():
    estado["conectado"] = True
    lbl_estado.config(text=f"Estado: Conectado a {ent_ip.get().strip()}", fg=ACCENT_CYAN)
    btn_conectar.config(text="Reconectar", state="normal")
    set_controles(True)
    _start_ultra_poll()   # solo leer distancia (sin frenar)

def on_desconectado(msg="No se pudo contactar el dispositivo."):
    estado["conectado"] = False
    lbl_estado.config(text=f"Estado: Desconectado. {msg}", fg=ERR_RED)
    btn_conectar.config(text="Conectar", state="normal")
    set_controles(False)
    _stop_ultra_poll()

def http_alive(ip, timeout=TIMEOUT):
    for path in ("/ping", "/"):
        try:
            r = requests.get(f"http://{ip}{path}", timeout=timeout,
                             headers={"Connection":"close"}, allow_redirects=False)
            if r.status_code < 500:
                return True
        except requests.exceptions.RequestException:
            pass
    return False

def verificar_conexion():
    ip = ent_ip.get().strip()
    if ip:
        lbl_estado.config(text="Estado: Verificando conexión Wi-Fi...", fg=WARN_ORANGE)
        btn_conectar.config(state="disabled")
        root.after(50, lambda: _hacer_verificacion(ip))
    else:
        lbl_estado.config(text="Intentando conectar por Bluetooth...", fg=WARN_ORANGE)
        btn_conectar.config(state="disabled")
        conectado = conectar_bluetooth()
        if not conectado:
            lbl_estado.config(text="Bluetooth no conectado", fg=ERR_RED)
        btn_conectar.config(state="normal")


def _hacer_verificacion(ip):
    if http_alive(ip):
        on_conectado()
    else:
        on_desconectado(f"No responde en {ip}. Verifica Wi-Fi/energía/servidor HTTP.")

def soft_warn(msg):
    if estado["conectado"]:
        lbl_estado.config(text=f"Estado: Conectado — {msg}", fg=WARN_ORANGE)

sender = CommandSender(
    get_ip_callable=lambda: ent_ip.get(),
    on_soft_error=soft_warn,
    on_hard_disconnect=lambda m: on_desconectado(f"{m} (revisa señal/energía).")
)

def enviar_comando(cmd):
    if estado["conectado"]:
        ip = ent_ip.get().strip()
        if ip:
            sender.queue(cmd)      # usa HTTP
        else:
            enviar_bt(cmd)         # usa Bluetooth


# ----------------------------- GUI helpers (imágenes y plano) -----------------------------
def _ph_from_image_or_fallback(path, size, kind):
    w, h = size
    try:
        if os.path.exists(path):
            im = Image.open(path).convert("RGBA").resize(size, Image.LANCZOS)
        else:
            raise FileNotFoundError
    except Exception:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([1,1,w-2,h-2], radius=min(w,h)//6,
                            fill=(20,24,34,255), outline=(60,64,80,255), width=2)
        if kind in ("up","down","left","right"):
            cx, cy = w//2, h//2; sz = int(min(w,h)*0.35)
            if   kind=="up":    poly=[(cx,cy-sz),(cx-sz,cy+sz),(cx+sz,cy+sz)]
            elif kind=="down":  poly=[(cx,cy+sz),(cx-sz,cy-sz),(cx+sz,cy-sz)]
            elif kind=="left":  poly=[(cx-sz,cy),(cx+sz,cy-sz),(cx+sz,cy+sz)]
            else:               poly=[(cx+sz,cy),(cx-sz,cy-sz),(cx-sz,cy+sz)]
            d.polygon(poly, fill=(124,58,237,255))
        else:
            d.rounded_rectangle([4,4,w-4,h-4], radius=min(w,h)//5, fill=(180,50,80,255))
            txt="DETENER"; tw=d.textlength(txt)
            d.text((w//2 - tw/2, h//2 - 6), txt, fill="white")
    return ImageTk.PhotoImage(im)

def rounded_card(w, h, r, top=CARD_TOP, bottom=CARD_BOT):
    grad = Image.new("RGBA", (w, h), (0,0,0,0))
    top_rgb = tuple(int(top.lstrip("#")[i:i+2], 16) for i in (0,2,4))
    bot_rgb = tuple(int(bottom.lstrip("#")[i:i+2], 16) for i in (0,2,4))
    dr = ImageDraw.Draw(grad)
    for y in range(h):
        t = y/(h-1) if h>1 else 0
        c = tuple(int(top_rgb[i]*(1-t) + bot_rgb[i]*t) for i in range(3))
        dr.line([(0,y),(w,y)], fill=(*c,255))
    mask = Image.new("L", (w,h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0,0,w-1,h-1], radius=r, fill=255)
    grad.putalpha(mask)
    return ImageTk.PhotoImage(grad)

def lerp(a,b,t): return a+(b-a)*t

def draw_plane(canvas, size, margin, persp=0.22, n=6):
    cx = size//2; w=h=size-2*margin
    top_w = int(w*(1-persp))
    TL=(cx-top_w//2, margin); TR=(cx+top_w//2, margin)
    BL=(cx-w//2,     margin+h); BR=(cx+w//2,     margin+h)
    canvas.create_polygon([*TL,*TR,*BR,*BL], fill="#0c1116", outline=PLANE_EDGE, width=2)
    for i in range(n):
        t=i/(n-1) if n>1 else 0
        x1,y1 = lerp(TL[0],TR[0],t), lerp(TL[1],TR[1],t)
        x2,y2 = lerp(BL[0],BR[0],t), lerp(BL[1],BR[1],t)
        canvas.create_line(x1,y1,x2,y2, fill=GRID_LINE, width=1)
        x3,y3 = lerp(TL[0],BL[0],t), lerp(TL[1],BL[1],t)
        x4,y4 = lerp(TR[0],BR[0],t), lerp(TR[1],BR[1],t)
        canvas.create_line(x3,y3,x4,y4, fill=GRID_LINE, width=1)
    return {"TL":TL,"TR":TR,"BL":BL,"BR":BR}

def bilinear(p00,p10,p01,p11,u,v):
    x = p00[0]*(1-u)*(1-v) + p10[0]*u*(1-v) + p01[0]*(1-u)*v + p11[0]*u*v
    y = p00[1]*(1-u)*(1-v) + p10[1]*u*(1-v) + p01[1]*(1-u)*v + p11[1]*u*v
    return x,y

def load_car_sprite(path, w):
    try:
        if not os.path.exists(path):
            raise FileNotFoundError(f"No existe: {path}")
        im = Image.open(path).convert("RGBA")
        ratio = w / float(im.width)
        im = im.resize((w, int(im.height*ratio)), Image.LANCZOS)
    except Exception as e:
        print("No pude cargar la imagen del carrito:", e)
        im = Image.new("RGBA", (w, w), (0,0,0,0))
        d = ImageDraw.Draw(im)
        d.ellipse([2,2,w-2,w-2], fill=(124,58,237,255))
    halo_size = int(max(im.width, im.height)*1.35)
    halo = Image.new("RGBA", (halo_size, halo_size), (0,0,0,0))
    d = ImageDraw.Draw(halo)
    d.ellipse([0,0,halo_size-1,halo_size-1], fill=(124,58,237,90))
    halo = halo.filter(ImageFilter.GaussianBlur(int(halo_size*0.22)))
    return im, halo

def sprite_from_angle(img, ang_deg):
    rotated = img.rotate(-ang_deg, resample=Image.BICUBIC, expand=True)
    return ImageTk.PhotoImage(rotated), rotated.width, rotated.height

# ===== SUBINTERFAZ LDR =====
class LDRFrame(tk.Frame):
    def __init__(self, master=None, **kwargs):
        super().__init__(master, **kwargs)
        self.config(bg="#222222", padx=10, pady=10)

        self.lbl_titulo = tk.Label(self, text="Sensor de Luz (LDR)", fg="white", bg="#222222",
                                   font=("Arial", 12, "bold"))
        self.lbl_titulo.pack(pady=5)

        self.lbl_valor = tk.Label(self, text="Valor: ---", fg="white", bg="#222222",
                                  font=("Consolas", 11))
        self.lbl_valor.pack()

        self.estado = tk.Canvas(self, width=30, height=30, bg="#222222", highlightthickness=0)
        self.estado.pack(pady=5)
        self.indicador = self.estado.create_oval(5, 5, 25, 25, fill="gray")

        self.running = True
        threading.Thread(target=self.actualizar_valor, daemon=True).start()

    def actualizar_valor(self):
        while self.running:
            try:
                resp = requests.get(f"http://{IP_PICO}/ldr", timeout=2)
                valor = int(resp.text.strip())
                self.lbl_valor.config(text=f"Valor: {valor}")

                # Cambia color según el valor
                color = "red" if valor < 1500 else "lime"
                self.estado.itemconfig(self.indicador, fill=color)

            except Exception:
                self.lbl_valor.config(text="Sin conexión")
                self.estado.itemconfig(self.indicador, fill="gray")

            time.sleep(0.5)

    def detener(self):
        self.running = False


# ----------------------------- Ventana principal -----------------------------
root = tk.Tk()
root.title("Pico W + Simulador 3D + Detección + Joystick (Firmata) — v2 (Velocímetro) + Deteccion PIR")
root.configure(bg=BG_APP)
root.geometry(f"{int(1220*SCALE)}x{int(950*SCALE)}")

# Encabezado conexión
frm_top = tk.Frame(root, padx=10, pady=10, bg=BG_APP)
frm_top.pack(fill="x")

tk.Label(frm_top, text="IP del Pico W:", fg=TEXT_MAIN, bg=BG_APP).grid(row=0, column=0, sticky="w")
ent_ip = tk.Entry(frm_top, width=18)
ent_ip.grid(row=0, column=1, padx=(6,10))
ent_ip.insert(0, "192.168.100.19")

btn_conectar = tk.Button(frm_top, text="Conectar", command=verificar_conexion,
                         bg="#151a23", fg=TEXT_MAIN, activebackground="#1f2330")
btn_conectar.grid(row=0, column=2, padx=(0,10))

lbl_estado = tk.Label(frm_top, text="Estado: Desconectado", fg=ERR_RED, bg=BG_APP)
lbl_estado.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8,0))

# --- NUEVO: Estado de detección visible en la parte superior ---
estado_texto = tk.StringVar(value="Esperando detección...")
estado_label = tk.Label(frm_top, textvariable=estado_texto,
                        font=("Segoe UI", 12, "bold"), fg="red", bg=BG_APP)
estado_label.grid(row=2, column=5, sticky="e", padx=(20,20), pady=(10,0))

# Opciones teclado / comportamiento
opciones = tk.Frame(frm_top, bg=BG_APP)
opciones.grid(row=2, column=0, columnspan=5, sticky="w", pady=(6,0))
tk.Label(opciones, text="Mapa de teclas:", fg=TEXT_MAIN, bg=BG_APP).grid(row=0, column=0, sticky="w")
modo_var = tk.StringVar(value=MODO_LR_FA)
tk.OptionMenu(opciones, modo_var, MODO_NORMAL, MODO_LR_FA).grid(row=0, column=1, padx=(6,12))
invertir_lr_var = tk.BooleanVar(value=False)
tk.Checkbutton(opciones, text="Invertir LR (adelante↔atrás)", variable=invertir_lr_var,
               fg=TEXT_MAIN, bg=BG_APP, selectcolor=BG_APP, activebackground=BG_APP).grid(row=0, column=2, padx=(6,12))
detener_release_var = tk.BooleanVar(value=False)
tk.Checkbutton(opciones, text="Enviar 'detener' al soltar", variable=detener_release_var,
               fg=TEXT_MAIN, bg=BG_APP, selectcolor=BG_APP, activebackground=BG_APP).grid(row=0, column=3, padx=(6,12))
tk.Label(opciones, text="(Rate-limit 200ms • 3 reintentos)", fg=TEXT_DIM, bg=BG_APP).grid(row=0, column=4)

# --- Panel Joystick (Firmata) ---
frm_js = tk.Frame(frm_top, bg=BG_APP)
frm_js.grid(row=3, column=0, columnspan=5, sticky="w", pady=(8,0))

tk.Label(frm_js, text="Arduino (Firmata) puerto:", fg=TEXT_MAIN, bg=BG_APP).grid(row=0, column=0, sticky="w")
ent_port = tk.Entry(frm_js, width=10)
ent_port.grid(row=0, column=1, padx=(6,10))
ent_port.insert(0, ARDUINO_PORT)

btn_js = tk.Button(frm_js, text="Conectar joystick", bg="#151a23", fg=TEXT_MAIN)
btn_js.grid(row=0, column=2, padx=(4,10))
lbl_js = tk.Label(frm_js, text="Joystick: desconectado", fg=TEXT_DIM, bg=BG_APP)
lbl_js.grid(row=0, column=3, padx=(6,0))
joy_mode_var = tk.StringVar(value=JOY_MODE_ARCADE)
tk.OptionMenu(frm_js, joy_mode_var, JOY_MODE_ARCADE, JOY_MODE_TANK).grid(row=0, column=4, padx=(10,0))

# Contenedor 2 columnas
frm_mid = tk.Frame(root, bg=BG_APP)
frm_mid.pack(fill="both", expand=True, padx=10, pady=10)


# -------- Panel de control (izquierda) --------
frm_left = tk.Frame(frm_mid, width=CTRL_W, height=CTRL_H, bg=BG_APP)
frm_left.pack(side="left", padx=(0,10), pady=5)
frm_left.pack_propagate(False)

ctrl_canvas = tk.Canvas(frm_left, width=CTRL_W, height=CTRL_H-20, bg=BG_APP, highlightthickness=0)
ctrl_canvas.pack()
card_ctrl = rounded_card(CTRL_W, CTRL_H-20, int(22*SCALE))
ctrl_canvas.create_image(0, 0, image=card_ctrl, anchor="nw")
ctrl_canvas._assets = [card_ctrl]
indicator = tk.Canvas(root, width=100, height=100, bg="#101820", highlightthickness=0)
circle = indicator.create_oval(10, 10, 90, 90, fill="gray")
indicator.place(x=1050, y=50)

flecha_arriba  = _ph_from_image_or_fallback(ruta_flecha_arriba,    (100,100), "up")
flecha_abajo   = _ph_from_image_or_fallback(ruta_flecha_abajo,     (100,100), "down")
flecha_derecha = _ph_from_image_or_fallback(ruta_flecha_derecha,   (100,100), "right")
flecha_izqda   = _ph_from_image_or_fallback(ruta_flecha_izquierda, (100,100), "left")
img_detener    = _ph_from_image_or_fallback(ruta_detener,          (150,150), "stop")

btn_up    = tk.Button(frm_left, image=flecha_arriba,  state="disabled", relief="flat", bd=0, cursor="hand2")
btn_down  = tk.Button(frm_left, image=flecha_abajo,   state="disabled", relief="flat", bd=0, cursor="hand2")
btn_right = tk.Button(frm_left, image=flecha_derecha, state="disabled", relief="flat", bd=0, cursor="hand2")
btn_left  = tk.Button(frm_left, image=flecha_izqda,   state="disabled", relief="flat", bd=0, cursor="hand2")
btn_stop  = tk.Button(frm_left, image=img_detener,    relief="flat", bd=0, cursor="hand2",
                      command=lambda: stop_all(send_hw=True))

btn_up.place(x=10, y=120)
btn_down.place(x=120, y=120)
btn_right.place(x=10, y=240)
btn_left.place(x=120, y=240)
btn_stop.place(x=35, y=370)
botones_mov = [btn_up, btn_down, btn_right, btn_left, btn_stop]
set_controles(False)


# ======================= CREAR Y MOSTRAR SENSOR LDR =======================
try:
    ldr_frame = LDRFrame(frm_mid)
    ldr_frame.place(x=1000, y=0)  # posición visible a la derecha y un poco más abajo del PIR
    ldr_frame.lift()  # traer al frente
except Exception as e:
    print("Error al crear el sensor LDR:", e)

# -------- Simulador 3D (derecha) --------
frm_right = tk.Frame(frm_mid, bg=BG_APP)
frm_right.pack(side="left", padx=(10,0), pady=5)

btn_img = tk.Button(frm_js, text="Elegir imagen del carrito",
                    bg="#151a23", fg=TEXT_MAIN, activebackground="#1f2330")
btn_img.grid(row=0, column=5, padx=(10,0))

cnv = tk.Canvas(frm_right, width=PANEL_SIZE, height=PANEL_SIZE, bg=BG_APP, highlightthickness=0)
cnv.pack(pady=8)

card_sim = rounded_card(PANEL_SIZE, PANEL_SIZE, int(22*SCALE))
cnv.create_image(0,0, image=card_sim, anchor="nw")
plane = draw_plane(cnv, PANEL_SIZE, PLANE_MARGIN, persp=PLANE_PERSPECT, n=GRID_N)
cnv._assets = [card_sim]

PLANE_CX = int((plane["TL"][0]+plane["TR"][0]+plane["BL"][0]+plane["BR"][0])/4)
PLANE_CY = int((plane["TL"][1]+plane["TR"][1]+plane["BL"][1]+plane["BR"][1])/4)

base_car_img, halo_img = load_car_sprite(IMG_PATH, SPRITE_W)
halo_ph  = ImageTk.PhotoImage(halo_img)
halo_id  = cnv.create_image(PLANE_CX, PLANE_CY, image=halo_ph)
cnv._assets.append(halo_ph)

car_ang = 0.0
car_img_ph, car_w, car_h = sprite_from_angle(base_car_img, car_ang)
car_id = cnv.create_image(PLANE_CX, PLANE_CY, image=car_img_ph)

info = tk.Label(frm_right, text="Flechas: mover/girar  |  Espacio: detener/soltar",
                fg=TEXT_MAIN, bg=BG_APP, font=("Segoe UI", 11))
info.pack(pady=(4,8))

def elegir_imagen():
    global base_car_img, halo_img, car_img_ph, car_w, car_h
    path = filedialog.askopenfilename(
        title="Elige la imagen del carrito",
        filetypes=[("Imágenes", "*.png;*.jpg;*.jpeg;*.bmp;*.webp")]
    )
    if not path: return
    base_car_img, halo_img = load_car_sprite(path, SPRITE_W)
    halo_ph_new = ImageTk.PhotoImage(halo_img)
    cnv.itemconfig(halo_id, image=halo_ph_new)
    cnv._assets.append(halo_ph_new)
    car_img_ph, car_w, car_h = sprite_from_angle(base_car_img, car_ang)
    cnv.itemconfig(car_id, image=car_img_ph)

btn_img.config(command=elegir_imagen)

def actualizar_estado(deteccion):
    if deteccion:
        estado_texto.set("¡Movimiento detectado!")
        indicator.itemconfig(circle, fill="red")
    else:
        estado_texto.set("Sin movimiento")
        indicator.itemconfig(circle, fill="gray")

def leer_pir():
    """Consulta periódicamente al servidor del Pico"""
    while True:
        try:
            r = requests.get(URL_PIR, timeout=2)
            if r.status_code == 200:
                data = r.text.strip()
                if data == "1":
                    root.after(0, actualizar_estado, True)
                else:
                    root.after(0, actualizar_estado, False)
            else:
                root.after(0, estado_texto.set, "Error en conexión")
        except:
            root.after(0, estado_texto.set, "No conectado")
            root.after(0, indicator.itemconfig, circle, {"fill": "gray"})
        time.sleep(1)

# ===== HILO DE LECTURA =====
threading.Thread(target=leer_pir, daemon=True).start()

# ---------- Distancia + Alerta objeto (sin frenar) ----------
ultra_ui = tk.Frame(frm_right, bg=BG_APP)
ultra_ui.pack(pady=(0,6))

tk.Label(ultra_ui, text="Distancia:", fg=TEXT_MAIN, bg=BG_APP).grid(row=0, column=0, sticky="w")
dist_text = tk.StringVar(value="— cm")
lbl_dist = tk.Label(ultra_ui, textvariable=dist_text, fg=ACCENT_CYAN, bg=BG_APP, font=("Segoe UI", 14, "bold"))
lbl_dist.grid(row=0, column=1, padx=(6,14))

alerta_var = tk.BooleanVar(value=True)
tk.Checkbutton(ultra_ui, text="Alerta objeto <", variable=alerta_var,
               fg=TEXT_MAIN, bg=BG_APP, selectcolor=BG_APP, activebackground=BG_APP)\
  .grid(row=0, column=2)

umbral_var = tk.IntVar(value=25)
umbral_entry = tk.Entry(ultra_ui, width=4, textvariable=umbral_var); umbral_entry.grid(row=0, column=3)
tk.Label(ultra_ui, text="cm", fg=TEXT_MAIN, bg=BG_APP).grid(row=0, column=4, padx=(2,8))

beep_var = tk.BooleanVar(value=False)
tk.Checkbutton(ultra_ui, text="Beep", variable=beep_var,
               fg=TEXT_MAIN, bg=BG_APP, selectcolor=BG_APP, activebackground=BG_APP)\
  .grid(row=0, column=5)
  



# Estado grande LIBRE / OBJETO
estado_ui = tk.Frame(frm_right, bg=BG_APP); estado_ui.pack(pady=(0,10))
tk.Label(estado_ui, text="Estado:", fg=TEXT_MAIN, bg=BG_APP).grid(row=0, column=0, sticky="w")
obj_text = tk.StringVar(value="Libre")
lbl_objeto = tk.Label(estado_ui, textvariable=obj_text, fg="#22c55e", bg=BG_APP, font=("Segoe UI", 16, "bold"))
lbl_objeto.grid(row=0, column=1, padx=(8,0), sticky="w")

ultra_job = None
objeto_presente = False

def _poll_ultrasonico():
    global ultra_job, objeto_presente
    if not estado["conectado"]:
        dist_text.set("— cm"); lbl_dist.config(fg=TEXT_DIM)
        obj_text.set("Libre"); lbl_objeto.config(fg="#94d82d")
        objeto_presente = False
        ultra_job = root.after(ULTRA_POLL_MS, _poll_ultrasonico)
        return
    ip = ent_ip.get().strip()
    try:
        r = requests.get(f"http://{ip}/distancia", timeout=TIMEOUT, headers={"Connection":"close"})
        d = None
        try: j = r.json(); d = j.get("cm", None)
        except ValueError:
            txt = r.text.strip()
            if txt and txt.lower() != "null":
                d = float(txt)
        if isinstance(d, (int, float)):
            dist_text.set(f"{d:.0f} cm")
            activo = bool(alerta_var.get())
            detecta = (d <= umbral_var.get()) if activo else False
            if detecta != objeto_presente and detecta and beep_var.get():
                root.bell()
            objeto_presente = detecta
            if detecta:
                obj_text.set("OBJETO"); lbl_objeto.config(fg=ERR_RED)
            else:
                obj_text.set("Libre");  lbl_objeto.config(fg=OK_GREEN)
        else:
            dist_text.set("— cm"); lbl_dist.config(fg=TEXT_DIM)
            obj_text.set("Libre");  lbl_objeto.config(fg="#94d82d")
            objeto_presente = False
    except requests.exceptions.RequestException:
        dist_text.set("— cm"); lbl_dist.config(fg=TEXT_DIM)
        obj_text.set("Libre");  lbl_objeto.config(fg="#94d82d")
        objeto_presente = False
    ultra_job = root.after(ULTRA_POLL_MS, _poll_ultrasonico)

def _start_ultra_poll():
    global ultra_job
    if ultra_job is None:
        ultra_job = root.after(100, _poll_ultrasonico)

def _stop_ultra_poll():
    global ultra_job
    if ultra_job is not None:
        root.after_cancel(ultra_job); ultra_job = None
    dist_text.set("— cm"); lbl_dist.config(fg=TEXT_DIM)
    obj_text.set("Libre");  lbl_objeto.config(fg="#94d82d")

# ------------------ Simulación y entrada por teclado/botones ------------------
teclas = set()
MOV_KEYS = ("Up","Down","Left","Right")

u, v = 0.5, 0.5
lin_speed = 0.0
ang_speed = 0.0
V_FWD, V_BACK, W_LEFT, W_RIGHT = 0.35, -0.35, +90.0, -90.0

def get_cmd_for_key(k):
    modo = modo_var.get()
    inv = invertir_lr_var.get()
    if modo == MODO_LR_FA:
        if k == "Left":   return "atras"    if inv else "adelante"
        if k == "Right":  return "adelante" if inv else "atras"
        if k == "Up":     return "girar_izquierda"
        if k == "Down":   return "girar_derecha"
    else:
        if k == "Up":     return "adelante"
        if k == "Down":   return "atras"
        if k == "Left":   return "girar_izquierda"
        if k == "Right":  return "girar_derecha"
    if k == "space":      return "detener"
    return None

def update_speeds():
    global lin_speed, ang_speed
    modo = modo_var.get()
    if modo == MODO_LR_FA:
        lin_speed = (V_FWD if "Left" in teclas else 0.0) + (V_BACK if "Right" in teclas else 0.0)
        ang_speed = (W_LEFT if "Up" in teclas else 0.0) + (W_RIGHT if "Down" in teclas else 0.0)
        if invertir_lr_var.get():
            lin_speed = -lin_speed
    else:
        lin_speed = (V_FWD if "Up" in teclas else 0.0) + (V_BACK if "Down" in teclas else 0.0)
        ang_speed = (W_LEFT if "Left" in teclas else 0.0) + (W_RIGHT if "Right" in teclas else 0.0)

def stop_all(send_hw=True):
    teclas.clear()
    if send_hw: enviar_comando("detener")
    _set_vel_display_async(0)

def key_down(e):
    k = e.keysym
    if k in MOV_KEYS and k not in teclas:
        teclas.add(k)
        cmd = get_cmd_for_key(k)
        if cmd:
            enviar_comando(cmd)
            # cuando enviamos comando discreto, ponemos una velocidad representativa
            if cmd in ("adelante","atras"):
                _set_vel_display_async(VEL_MAX)
            elif cmd in ("girar_izquierda","girar_derecha"):
                _set_vel_display_async(int(VEL_MAX*0.7))
    elif k == "space":
        stop_all(send_hw=True)

def key_up(e):
    k = e.keysym
    if k in MOV_KEYS and k in teclas:
        teclas.remove(k)
        if detener_release_var.get():
            enviar_comando("detener")
            _set_vel_display_async(0)

root.bind("<KeyPress>", key_down)
root.bind("<KeyRelease>", key_up)

def _btn_press(k):
    if k not in teclas:
        teclas.add(k)
        cmd = get_cmd_for_key(k)
        if cmd:
            enviar_comando(cmd)
            if cmd in ("adelante","atras"):
                _set_vel_display_async(VEL_MAX)
            elif cmd in ("girar_izquierda","girar_derecha"):
                _set_vel_display_async(int(VEL_MAX*0.7))
def _btn_release(k):
    if k in teclas:
        teclas.remove(k)
        if detener_release_var.get():
            enviar_comando("detener")
            _set_vel_display_async(0)

btn_up.bind("<ButtonPress-1>",   lambda _e: _btn_press("Up"))
btn_up.bind("<ButtonRelease-1>", lambda _e: _btn_release("Up"))
btn_down.bind("<ButtonPress-1>",   lambda _e: _btn_press("Down"))
btn_down.bind("<ButtonRelease-1>", lambda _e: _btn_release("Down"))
btn_left.bind("<ButtonPress-1>",   lambda _e: _btn_press("Left"))
btn_left.bind("<ButtonRelease-1>", lambda _e: _btn_release("Left"))
btn_right.bind("<ButtonPress-1>",   lambda _e: _btn_press("Right"))
btn_right.bind("<ButtonRelease-1>", lambda _e: _btn_release("Right"))

# --------------------- Joystick / Firmata ---------------------
js_board = None
x1_pin = y1_pin = x2_pin = y2_pin = None
joy_job = None
last_dir_cmd = None
_last_vel_ts = 0
_last_vel_val = -1

def _norm01_to_sym(v, dead=JOY_DEAD):
    if v is None: return 0.0
    v = max(0.0, min(1.0, float(v)))
    c = (v - 0.5) * 2.0
    if abs(c) < dead: return 0.0
    if c > 0: c = (c - dead) / (1.0 - dead)
    else:     c = (c + dead) / (1.0 - dead)
    return max(-1.0, min(1.0, c))

def _set_vel_display_async(pwm):
    """Actualiza el objetivo del velocímetro de forma 'thread-safe'."""
    global _vel_target_pwm
    p = int(max(0, min(255, pwm)))
    _vel_target_pwm = p
    # solicitamos evaluación/animación en el hilo de GUI
    try:
        root.after(0, _ensure_vel_anim)
    except Exception:
        pass

def _enviar_velocidad(pwm):
    global _last_vel_ts, _last_vel_val, displayed_pwm
    if not estado["conectado"]:
        return
    pwm = int(max(0, min(255, pwm)))
    now = time.time() * 1000
    if (abs(pwm - _last_vel_val) < VEL_STEP) and (now - _last_vel_ts < VEL_SEND_MS):
        return
    try:
        ip = ent_ip.get().strip()
        if ip:
            requests.get(f"http://{ip}/velocidad?v={pwm}", timeout=TIMEOUT,
                         headers={"Connection":"close"}, allow_redirects=False)
            _last_vel_val = pwm; _last_vel_ts = now
            # Actualizamos el velocímetro con la velocidad realmente enviada
            displayed_pwm = pwm
            _set_vel_display_async(pwm)
    except requests.exceptions.RequestException:
        pass

def _decidir_y_enviar(v_lin, v_ang):
    """v_lin (+adelante), v_ang (+derecha) ∈ [-1..1] -> comandos discretos + /velocidad."""
    global last_dir_cmd
    mag = max(abs(v_lin), abs(v_ang))
    if mag < 0.05:
        if NEUTRAL_STOP and last_dir_cmd not in (None, "detener") and estado["conectado"]:
            enviar_comando("detener")
            last_dir_cmd = "detener"
            _set_vel_display_async(0)
        return
    if abs(v_lin) >= abs(v_ang):
        dir_cmd = "adelante" if v_lin > 0 else "atras"
    else:
        dir_cmd = "girar_derecha" if v_ang > 0 else "girar_izquierda"
    if estado["conectado"] and dir_cmd != last_dir_cmd:
        enviar_comando(dir_cmd)
        last_dir_cmd = dir_cmd
    pwm = int(VEL_MIN + (VEL_MAX - VEL_MIN) * mag)
    _enviar_velocidad(pwm)

def _joy_arcade_step():
    # 1 joystick: X=A0 (giro), Y=A1 (avance)
    if x1_pin is None or y1_pin is None: return
    x = x1_pin.read(); y = y1_pin.read()
    nx = _norm01_to_sym(x); ny = _norm01_to_sym(y)
    if INV_X: nx = -nx
    if INV_Y: ny = -ny
    _decidir_y_enviar(v_lin=ny, v_ang=nx)

def _joy_tank_step():
    # 2 joysticks: Y izq=A1, Y der=A2
    if y1_pin is None or y2_pin is None: return
    ly = _norm01_to_sym(y1_pin.read()); ry = _norm01_to_sym(y2_pin.read())
    if INV_Y: ly, ry = -ly, -ry
    v = (ly + ry) / 2.0
    w = (ry - ly) / 2.0
    _decidir_y_enviar(v_lin=v, v_ang=w)

def _joy_poll():
    global joy_job
    modo = joy_mode_var.get()
    try:
        if js_board is not None:
            if   modo == JOY_MODE_TANK:   _joy_tank_step()
            else:                         _joy_arcade_step()
    except Exception:
        pass
    joy_job = root.after(JOY_POLL_MS, _joy_poll)

def _start_joy_poll():
    global joy_job
    if joy_job is None:
        joy_job = root.after(200, _joy_poll)

def _stop_joy_poll():
    global joy_job
    if joy_job is not None:
        root.after_cancel(joy_job); joy_job = None

def firmata_connect(port=None):
    """Conecta al Arduino UNO con StandardFirmata y habilita A0,A1,A2,A3."""
    global js_board, x1_pin, y1_pin, x2_pin, y2_pin, last_dir_cmd
    if not USE_JOYSTICK:
        lbl_js.config(text="Joystick: desactivado (USE_JOYSTICK=False)", fg=WARN_ORANGE); return
    if Arduino is None:
        lbl_js.config(text="Falta pyfirmata (pip install pyfirmata)", fg=ERR_RED); return
    try:
        p = (port or ent_port.get()).strip() or ARDUINO_PORT
        js_board = Arduino(p)
        it = util.Iterator(js_board); it.start()
        # Joy 1 (X=A0, Y=A1). Joy 2 (X=A3, Y=A2) por compatibilidad con tu script.
        x1_pin = js_board.get_pin('a:0:i'); y1_pin = js_board.get_pin('a:1:i')
        x2_pin = js_board.get_pin('a:3:i'); y2_pin = js_board.get_pin('a:2:i')
        for pin in (x1_pin, y1_pin, x2_pin, y2_pin):
            if pin: pin.enable_reporting()
        lbl_js.config(text=f"Joystick: conectado a {p}", fg=OK_GREEN)
        btn_js.config(text="Desconectar joystick", command=firmata_disconnect)
        last_dir_cmd = None
        _start_joy_poll()
    except Exception as e:
        lbl_js.config(text=f"Joystick: error {e}", fg=ERR_RED)
        js_board = None

def firmata_disconnect():
    global js_board, x1_pin, y1_pin, x2_pin, y2_pin, last_dir_cmd
    _stop_joy_poll()
    try:
        if js_board: js_board.exit()
    except: pass
    js_board = None
    x1_pin=y1_pin=x2_pin=y2_pin=None
    last_dir_cmd = None
    lbl_js.config(text="Joystick: desconectado", fg=TEXT_DIM)
    btn_js.config(text="Conectar joystick", command=lambda: firmata_connect(ent_port.get()))

btn_js.config(command=lambda: firmata_connect(ent_port.get()))

# ------------------ Bucle del simulador ------------------
_last = time.time()
def step():
    global u, v, car_ang, car_img_ph, car_w, car_h, _last
    now = time.time(); dt = now - _last; _last = now
    update_speeds()
    if lin_speed or ang_speed:
        th = math.radians(car_ang)
        du = math.sin(th) * (lin_speed * dt)
        dv = -math.cos(th) * (lin_speed * dt)
        u = max(0.02, min(0.98, u + du))
        v = max(0.02, min(0.98, v + dv))
        car_ang = (car_ang + ang_speed * dt) % 360
        car_img_ph, car_w, car_h = sprite_from_angle(base_car_img, car_ang)
        cnv.itemconfig(car_id, image=car_img_ph)
    TL, TR, BL, BR = plane["TL"], plane["TR"], plane["BL"], plane["BR"]
    px, py = bilinear(TL, TR, BL, BR, u, v)
    cnv.coords(halo_id, px, py); cnv.coords(car_id, px, py)
    root.after(16, step)

root.after(16, step)


# ------------------ Bucle del simulador ------------------
# (ya definido arriba; step() y root.after(16, step) activados)

# Cierre limpio (corta Firmata si está conectado)
def _on_close():
    try: firmata_disconnect()
    except: pass
    root.destroy()

root.protocol("WM_DELETE_WINDOW", _on_close)

# ------------------ Integraciones adicionales ------------------
# Cuando se cambia el VEL por UI (por ejemplo por joystick), _enviar_velocidad
# ya llama a _set_vel_display_async para que el velocímetro refleje lo enviado.
# Además, cuando se envían comandos discretos por teclado/botones, se actualiza
# de forma representativa (adelante->VEL_MAX, girar->0.7*VEL_MAX, detener->0).

# ------------------ Lanzamiento principal ------------------
# Ya hemos enlazado todo: inicialización de animación hecha en _set_vel_display_async
# y los loop 'step' y pollings están programados. Solo hay que arrancar la GUI.
root.mainloop()