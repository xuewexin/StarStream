<div align="center">

<p align="center">
  <b>Idiomas:</b><br>
  <a href="README.md">简体中文</a> •
  <a href="README_zh-TW.md">繁體中文</a> •
  <a href="README_en.md">English</a> •
  <a href="README_ja.md">日本語</a> •
  <a href="README_ko.md">한국어</a> •
  <a href="README_fr.md">Français</a> •
  <a href="README_de.md">Deutsch</a> •
  <a href="README_es.md">Español</a> •
  <a href="README_ru.md">Русский</a> •
  <a href="README_pt.md">Português</a>
</p>

<p align="center">
  <img src="docs/images/starstream_logo.png" width="144" alt="StarStream Pro Logo">
</p>

# StarStream Pro — Descargador y Sniffer de Medios Todo en Uno

**Extensión multiplataforma para detectar audio, vídeo y archivos · Cliente de escritorio multihilo de nivel industrial · Aplicación Android nativa con mezcla por hardware**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_v3.4.1_Portable.zip">
    <img src="https://img.shields.io/badge/Paquete%20Portátil-StarStream_v3.4.1_Portable.zip-2563eb?style=for-the-badge" alt="Descargar paquete portátil">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream.exe">
    <img src="https://img.shields.io/badge/Cliente%20Independiente-StarStream.exe-059669?style=for-the-badge" alt="Descargar ejecutable independiente">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip">
    <img src="https://img.shields.io/badge/Extensión%20Sniffer-Extension_v3.4.1.zip-7c3aed?style=for-the-badge" alt="Descargar extensión del navegador">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream-Android-v3.4.1.apk">
    <img src="https://img.shields.io/badge/APK%20Android-StarStream--Android--v3.4.1.apk-0284c7?style=for-the-badge" alt="Descargar APK de Android">
  </a>
</p>

> [!IMPORTANT]
> ### Experiencia unificada en escritorio, extensión y Android (`v3.4.1`)
> - **Novedades v3.4.1**: Temas claro/oscuro unificados en las 3 plataformas, extracción y fusión de danmaku, vista previa con transcodificación FFmpeg en tiempo real, selección/deselección masiva, tarjeta de análisis móvil unificada, descarga sin marcas de agua y captura adaptativa dual mejorada.
> - **Extensión sniffer para navegador (Manifest V3)**: captura transmisiones reales HLS (M3U8), DASH (MPD) y MP4. Incluye un **centro de reglas de sitios y prioridades múltiples**, aprende patrones de títulos y posiciones de streams en el DOM, permite fijar o excluir dominios completos y sincroniza bidireccionalmente con el escritorio. También permite eliminar segmentos publicitarios de M3U8 y muestra una cápsula flotante de descarga.
> - **Cliente de escritorio (PyQt5 + N_m3u8DL-RE + FFmpeg)**: descarga por bloques multihilo, mezcla sin pérdida de audio y vídeo en MP4, descifrado AES-128, edición completa de tareas (nombre, proxy, formato, interruptores de token y reparación de segmentos), previsualización de segmentos M3U8 para eliminar anuncios y guía interactiva paso a paso.
> - **Cliente Android (Kotlin nativo + FFmpegKit)**: navegador sniffer minimalista en modo incógnito/multinúcleo, búsqueda en tiempo real en la lista de descargas, **caja de herramientas multimedia completa** (conversión y renombrado, escaneo de 27 formatos, ordenación y metadatos, rutas personalizadas y escaneo por carpetas, descifrado local de M3U8/segmentos antes de fusionar y exportar a la galería), reproducción mientras descarga y vista previa con reproductor externo.

<p align="center">
  <a href="#showcase">Capturas</a> •
  <a href="#download">Descargas</a> •
  <a href="#features">Funciones</a> •
  <a href="#android">Android</a> •
  <a href="#extension">Extensión</a> •
  <a href="#faq">Preguntas</a>
</p>

</div>

---

<a id="why"></a>
## 💡 ¿Por qué elegir StarStream Pro?

| Problema habitual | Solución de StarStream Pro |
|---|---|
| El reproductor oculta resoluciones y URL reales de segmentos | Analiza listas Master M3U8 y DASH y muestra calidades como 4K, 1080P y 720P |
| Las transmisiones separadas de audio y vídeo producen vídeo sin sonido | Captura y empareja la pista de audio más compatible y la mezcla localmente en un MP4 estándar |
| Hacer clic episodio a episodio en cursos y series es tedioso | El escaneo de episodios y la descarga por lotes nombran y archivan automáticamente en carpetas ordenadas |
| La protección antihotlink causa errores 403 | Extrae `Referer`, `Cookie` y `User-Agent` del navegador y los alinea con la salida del proxy activo |
| Previsualizar vídeos grandes mientras se descargan en el móvil es lento | Un proxy de búfer local en `127.0.0.1` lee al instante los segmentos ya escritos y permite ver mientras descarga |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 Capturas reales

### 🖥️ Capturas del escritorio

> Interfaz oscura y uniforme: centro de descargas, cápsula flotante web, panel de la extensión, configuración de concurrencia, caja de herramientas FFmpeg y mejora de calidad global.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>Centro principal de descargas</b><br>
<sub>Progreso, velocidad y tiempo restante en una vista, con estado del motor en tiempo real</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="Centro de descargas de StarStream">
</td>
<td width="50%" align="center" valign="top">
<b>Cápsula flotante web · Envío con un clic</b><br>
<sub>Detecta calidad y duración M3U8; admite velocidad, seguimiento de proxy y envío con un clic</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Cápsula flotante de sniffer web">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Panel de la extensión</b><br>
<sub>Lista todos los streams de la página; detecta segmentos cifrados y permite descarga y vista previa</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="Panel de la extensión sniffer">
</td>
<td width="50%" align="center" valign="top">
<b>Concurrencia y puertos</b><br>
<sub>Tareas/hilos, puerto de escucha, limpieza automática de segmentos y filtro de anuncios</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="Configuración de concurrencia y puertos">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Caja de herramientas multimedia FFmpeg</b><br>
<sub>Conversión, mezcla de audio/vídeo, extracción de audio y recorte sin pérdida</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="Caja de herramientas FFmpeg">
</td>
<td width="50%" align="center" valign="top">
<b>Ajustes globales · Rutas y calidad</b><br>
<sub>Carpetas de descarga/segmentos, detección del motor, remux automático y superresolución</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="Ajustes globales y mejora de calidad">
</td>
</tr>
</table>

### 📱 Capturas de Android

> Cliente Kotlin nativo con navegador sniffer minimalista, lista de descargas en tiempo real y vista previa local.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Navegador minimalista de Android">
<b>Navegador minimalista StarStream</b><br>
<sub>Cambio de núcleo, renovación de identidad y acceso limpio a contenido multimedia</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Lista de descargas de Android">
<b>Lista de descargas · Ver mientras descarga</b><br>
<sub>Progreso, velocidad y tamaño en una vista</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Reproductor de vista previa en Android">
<b>Reproductor local · Vista previa en línea</b><br>
<sub>Abre al instante los segmentos guardados; velocidad y pantalla completa</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Funciones de Android

El código fuente nativo de Android está en [android_app/](android_app/); los paquetes compilados están disponibles en Releases:

- **Navegador incógnito y multinúcleo**: página de inicio sin anuncios, interruptor de privacidad, varios presets de núcleo de escritorio/móvil y renovación de identidad con un toque. Incluye carpetas de marcadores plegables, historial persistente y restauración de pestañas.
- **Caja de herramientas multimedia avanzada (`ToolboxActivity`)**:
  - **Conversión y renombrado sincronizado**: `FFmpegKit` admite MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC y más, con nombres personalizados y exportación a la galería.
  - **Escaneo de formatos, ordenación y metadatos**: cubre 27 formatos de vídeo, carpetas de descarga del navegador y cachés locales; ordena por tiempo, nombre o tamaño y muestra ruta, duración y resolución.
  - **Rutas personalizadas, escaneo por carpeta y descifrado/fusión**: un componente compartido gestiona rutas de escaneo y limpieza de caché; detecta `.m3u8` y directorios de segmentos, descifra AES-128 antes de fusionar y permite renombrar y convertir.
- **Gestión completa de tareas, búsqueda y reglas**: búsqueda en tiempo real; detalles de segmentos faltantes y errores, cambio de nombre/proxy/formato, control de tokens y eliminación de anuncios global o por tarea, reparación de segmentos, reglas de sitios y prioridades de vídeo.
- **Ver mientras descarga y concurrencia flexible**: proxy HTTP local antihotlink, vista previa con reproductor externo, guía interactiva y selección de almacenamiento SAF.

---

<a id="download"></a>
## 📦 Descargas y versiones

| Versión | Componentes | Ideal para | Enlace |
|---|---|---|---|
| **Paquete portátil completo** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + documentación | **Recomendado para usuarios sin entorno configurado**; extraer y ejecutar | [StarStream_v3.4.1_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_v3.4.1_Portable.zip) |
| **Ejecutable independiente** | Programa único con detección automática del motor | Usuarios con `FFmpeg`; ejecutar en una carpeta vacía | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream.exe) |
| **Paquete de extensión** | Directorio de extensión Manifest V3 | Uso junto al escritorio para sniffer flotante y envío por lotes | [StarStream_Browser_Extension_v3.4.1.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip) |
| **APK de Android** | Paquete Kotlin nativo con navegador, herramientas y mezcla por hardware | Sniffer móvil, conversión, reproducción durante descarga y exportación | [StarStream-Android-v3.4.1.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream-Android-v3.4.1.apk) |

---

<a id="features"></a>
## ⚡ Aspectos destacados de arquitectura

| Capacidad | Implementación en StarStream Pro |
|---|---|
| **Captura de red multiprotocolo** | Integración profunda con elementos multimedia y solicitudes asíncronas; segmentos HLS cifrados, audio/vídeo DASH separados y descargas por bloques reanudables |
| **MP4 estándar automatizado** | FFmpeg en escritorio; `FFmpegKit` y motor nativo de respaldo en Android; mezcla sin pérdida y sincronización de audio/vídeo |
| **Alineación antihotlink** | Hereda Referer, Cookie, User-Agent y canal de proxy del contexto del navegador para reducir errores 403 |
| **Mejora opcional de calidad (desactivada por defecto)** | Nitidez local o superresolución de código abierto; todo se ejecuta localmente sin límites en la nube |
| **Código abierto y transparente** | Código público de escritorio, extensión y Android; sin funciones de pago, anuncios ni vinculación forzada |

---

<a id="extension"></a>
## 🧩 Instalación de la extensión

1. Descarga y extrae [StarStream_Browser_Extension_v3.4.1.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip), o usa directamente [m3u8-sniffer-extension/](m3u8-sniffer-extension/).
2. Abre la página de extensiones del navegador y activa el **modo desarrollador**.
3. Haz clic en **Cargar extensión sin empaquetar**, selecciona `m3u8-sniffer-extension` y fíjala a la barra de herramientas.

---

## 🚀 Compilar desde el código fuente

### Cliente de escritorio (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Cliente Android (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ Preguntas frecuentes

<details>
<summary><b>1. ¿Por qué el escritorio necesita la extensión?</b></summary>
<p>La extensión detecta en tiempo real streams, menús de episodios y credenciales antihotlink. El escritorio se centra en descargas por bloques de alta concurrencia y mezcla FFmpeg sin pérdida. Se comunican por el puerto local <code>18910</code>; también puedes copiar el comando para usar el motor desde la terminal.</p>
</details>

<details>
<summary><b>2. ¿Por qué algunos vídeos necesitan el mismo proxy que el navegador?</b></summary>
<p>Muchos servicios vinculan el acceso a segmentos con la IP de salida de la solicitud web. La coincidencia automática del proxy del navegador alinea el descargador y puede resolver errores 403 o tiempos de espera.</p>
</details>

<details>
<summary><b>3. ¿Cómo se garantizan calidad y audio en Android?</b></summary>
<p>La app incluye motores de análisis y mezcla por hardware, prioriza pistas AAC compatibles y puede analizar listas de audio HLS independientes. Durante descargas grandes, “ver mientras descarga” permite confirmar imagen y sonido en cuanto hay segmentos disponibles.</p>
</details>

---

## ☕ Apoya al autor

Si **StarStream Pro** te ahorra tiempo, deja una ⭐ o invita al autor a un café mediante Alipay o WeChat Pay:

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="Código QR de Alipay">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="Código QR de WeChat Pay">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ Aviso legal

Este proyecto es solo un ejemplo de aprendizaje e investigación sobre análisis de protocolos de streaming, programación de red multihilo e ingeniería de UI multiplataforma. No proporciona, aloja ni distribuye contenido audiovisual protegido por derechos de autor. Los usuarios deben cumplir las leyes aplicables, respetar a los autores y usar las descargas únicamente para copias personales legales y pruebas técnicas. Se prohíbe el uso comercial o la redistribución no autorizada; la responsabilidad legal recae en el usuario.

---

## 📬 Contacto y agradecimientos

- **Autor**: `xuewexin`
- **Repositorio**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **Correo**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **Agradecimientos**: [FFmpeg](https://ffmpeg.org/) y [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). Licencia [MIT](LICENSE).
