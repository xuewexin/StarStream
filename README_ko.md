<div align="center">

<p align="center">
  <b>언어:</b><br>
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

# StarStream Pro — 올인원 미디어 스니퍼 & 다운로더

**웹 오디오·비디오·파일 스마트 감지 확장 프로그램 · 산업급 멀티스레드 데스크톱 클라이언트 · 하드웨어 믹싱을 지원하는 네이티브 Android 앱**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_v3.4.2_Portable.zip">
    <img src="https://img.shields.io/badge/휴대용_패키지-StarStream_v3.4.2_Portable.zip-2563eb?style=for-the-badge" alt="휴대용 패키지 다운로드">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe">
    <img src="https://img.shields.io/badge/독립_실행파일-StarStream.exe-059669?style=for-the-badge" alt="독립 실행 파일 다운로드">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip">
    <img src="https://img.shields.io/badge/브라우저_확장프로그램-Extension_v3.4.2.zip-7c3aed?style=for-the-badge" alt="브라우저 확장 프로그램 다운로드">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk">
    <img src="https://img.shields.io/badge/Android%20APK-StarStream--Android--v3.4.2.apk-0284c7?style=for-the-badge" alt="Android APK 다운로드">
  </a>
</p>

> [!IMPORTANT]
> ### 데스크톱 + 브라우저 확장 + Android 통합 경험 (`v3.4.2` 주요 업데이트)
> - **v3.4.2 업데이트**: 3플랫폼 통합 라이트/다크 테마 UI, 탄막 크롤링 및 영상 병합, 실시간 FFmpeg 호환 트랜스코딩 미리보기 폴백, 전체 선택/해제, 모바일 통합 파서 카드 및 워터마크 없는 원본 일괄 다운로드, 적응형 듀얼 스트림 캡처 강화.
> - **브라우저 스니퍼 확장 프로그램 (Manifest V3)**: HLS(M3U8), DASH(MPD), MP4 등 실제 미디어 스트림을 자동으로 캡처합니다. **사이트 규칙 및 다중 우선순위 설정 센터**는 웹 DOM 제목과 스트림 위치 패턴을 학습하고, 전체 사이트 우선 고정·제외 규칙을 만들며 데스크톱과 실시간 양방향 동기화됩니다. M3U8 광고 세그먼트 선택 삭제와 플로팅 다운로드 캡슐도 제공합니다.
> - **데스크톱 클라이언트 (PyQt5 + N_m3u8DL-RE + FFmpeg)**: 산업급 멀티스레드 분할 다운로드, 오디오/비디오 무손실 믹싱 MP4, AES-128 복호화, 작업 상세에서 이름 변경·프록시·형식·토큰 스위치·누락 세그먼트 보완, M3U8 단일 세그먼트 미리보기 광고 제거, 스포트라이트 단계별 가이드를 지원합니다.
> - **Android 클라이언트 (네이티브 Kotlin + FFmpegKit)**: 시크릿/다중 커널 미니멀 스니퍼 브라우저, 다운로드 목록 실시간 검색, **올인원 멀티미디어 도구 상자**(형식 변환 및 이름 변경, 전체 기기 27가지 형식 스캔과 정렬·속성 보기, 공유 사용자 지정 경로 및 지정 폴더 범위 스캔, 로컬 M3U8/암호화 세그먼트 복호화 후 병합·형식 변환·앨범 내보내기), 다운로드 중 재생 및 외부 플레이어 미리보기를 제공합니다.

<p align="center">
  <a href="#showcase">실제 화면</a> •
  <a href="#download">다운로드</a> •
  <a href="#features">주요 기능</a> •
  <a href="#android">Android</a> •
  <a href="#extension">확장 프로그램</a> •
  <a href="#faq">FAQ</a>
</p>

</div>

---

<a id="why"></a>
## 💡 왜 StarStream Pro인가요?

| 흔한 다운로드 문제 | StarStream Pro의 해결 방식 |
|---|---|
| 웹 플레이어가 화질과 실제 세그먼트 주소를 숨김 | Master M3U8과 DASH 매니페스트를 자동 분석하고 4K/1080P/720P 등 화질을 직관적으로 표시 |
| 오디오·비디오가 분리되어 다운로드하면 소리가 없음 | 호환성이 가장 높은 오디오 트랙을 자동으로 캡처·매칭하고 로컬에서 표준 MP4로 무손실 믹싱 |
| 강의나 시리즈를 매번 클릭하는 것이 번거로움 | 에피소드 스캔과 일괄 크롤링으로 순서대로 이름 지정하고 독립 폴더에 보관 |
| 엄격한 핫링크 방지로 403 오류가 자주 발생 | 브라우저의 `Referer`, `Cookie`, `User-Agent`를 추출하고 현재 프록시 출발 IP와 정확히 맞춤 |
| 모바일에서 큰 영상을 다운로드하며 미리 보기 어려움 | 로컬 `127.0.0.1` 스트리밍 버퍼 프록시가 저장된 세그먼트를 즉시 읽어 다운로드 중 재생과 외부 플레이어 미리보기 지원 |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 실제 구동 화면

### 🖥️ 데스크톱 화면

> 다크 테마로 통일된 다운로드 컨트롤 센터, 웹 플로팅 캡슐, 확장 프로그램 패널, 동시성 설정, FFmpeg 도구 상자, 전역 화질 향상.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>메인 다운로드 컨트롤 센터</b><br>
<sub>작업 진행률, 속도, 남은 시간을 한 화면에서 관리하고 로컬 엔진 상태를 실시간 표시</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="StarStream 데스크톱 메인 화면">
</td>
<td width="50%" align="center" valign="top">
<b>웹 플로팅 캡슐 · 원클릭 전송</b><br>
<sub>M3U8 화질과 길이를 자동 인식하고 배속, 프록시 추적, 원클릭 전송 지원</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="웹 플로팅 스니퍼 캡슐">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>브라우저 확장 프로그램 스니핑 패널</b><br>
<sub>현재 페이지의 모든 미디어 스트림을 나열하고 암호화 세그먼트 인식·다운로드·미리보기 지원</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="브라우저 확장 프로그램 스니핑 패널">
</td>
<td width="50%" align="center" valign="top">
<b>동시성 및 포트 설정</b><br>
<sub>동시 작업/스레드, 수신 포트, 임시 세그먼트 자동 정리, 광고 필터를 한곳에서 제어</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="동시성 및 포트 설정">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>FFmpeg 멀티미디어 도구 상자</b><br>
<sub>형식 변환, 오디오/비디오 믹싱, 오디오 추출, 무손실 편집을 하나로 통합</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="FFmpeg 멀티미디어 도구 상자">
</td>
<td width="50%" align="center" valign="top">
<b>전역 설정 · 경로 및 화질 향상</b><br>
<sub>다운로드/세그먼트 폴더, 엔진 감지, 자동 리믹스, 초해상도 화질 향상</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="전역 설정 및 화질 향상">
</td>
</tr>
</table>

### 📱 Android 실제 화면

> 네이티브 Kotlin 클라이언트. 미니멀한 시크릿 스니퍼 브라우저, 실시간 다운로드 목록, 로컬 온라인 미리보기.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 미니멀 브라우저">
<b>StarStream 미니멀 브라우저</b><br>
<sub>다중 커널 전환, ID 새로고침, 깨끗한 미디어 진입점</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 다운로드 목록">
<b>다운로드 목록 · 다운로드 중 재생</b><br>
<sub>진행률, 속도, 크기를 한 화면에서 확인</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 온라인 미리보기 플레이어">
<b>로컬 플레이어 · 온라인 미리보기</b><br>
<sub>저장된 세그먼트를 즉시 재생하고 배속·전체 화면 지원</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Android 주요 기능

Android 네이티브 소스는 [android_app/](android_app/)에 있으며, 빌드 결과물은 Releases에서 받을 수 있습니다.

- **시크릿 & 다중 커널 미니멀 브라우저**: 광고 없는 시작 페이지, 시크릿 브라우징 토글, 다양한 데스크톱/모바일 커널 프리셋, 원클릭 **ID 새로고침**. 접을 수 있는 북마크 폴더, 기록 영속화, 닫지 않은 탭 복원도 지원합니다.
- **Android 슈퍼 멀티미디어 도구 상자 (`ToolboxActivity`)**:
  - **형식 변환 + 동기화 이름 변경**: `FFmpegKit`로 MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC 등을 상호 변환하고, 사용자 지정 출력 이름과 시스템 앨범 내보내기를 지원합니다.
  - **전체 기기 형식 스캔·정렬·속성 보기**: 27가지 동영상 형식, 브라우저 다운로드 디렉터리, 로컬 캐시를 포함하며 시간/이름/크기 정렬, 경로·길이·해상도 등 상세 속성, 온라인 미리보기와 앨범 내보내기를 제공합니다.
  - **사용자 지정 경로 + 지정 폴더 스캔 & 암호화 세그먼트 복호화 병합 변환**: 전체 스캔과 캐시 정리가 공통 경로 선택 컴포넌트를 사용합니다. `.m3u8`과 세그먼트 디렉터리를 자동 탐지하고 AES-128 암호화가 있으면 복호화 후 병합하며, 병합 전 이름 변경과 원클릭 형식 변환을 지원합니다.
- **전체 작업 관리·검색·규칙 우선순위**: 실시간 키워드 검색, 미다운로드 세그먼트와 오류 확인, 제목/프록시/형식 수정, 전역/작업별 토큰 새로고침 및 광고 제거, 누락 세그먼트 보완, 사이트 전체 규칙과 여러 동영상 선호도 우선순위 설정.
- **다운로드 중 재생과 유연한 동시성**: 로컬 방지핫링크 HTTP 스트리밍 프록시, 외부 플레이어 미리보기, 스포트라이트 단계별 가이드, SAF 사용자 지정 저장 경로.

---

<a id="download"></a>
## 📦 릴리스 및 다운로드

| 릴리스 | 포함 구성 요소 | 적합한 사용자 | 다운로드 |
|---|---|---|---|
| **데스크톱 전체 휴대용 패키지** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + 문서 | **환경 구성이 필요 없는 사용자에게 추천**; 압축 해제 후 바로 사용 | [StarStream_v3.4.2_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_v3.4.2_Portable.zip) |
| **독립 데스크톱 실행 파일** | 로컬 엔진을 자동 탐지하는 단일 프로그램 | 이미 `FFmpeg`가 있는 사용자; 빈 폴더에 넣고 실행 | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe) |
| **브라우저 확장 프로그램 패키지** | Manifest V3 순수 확장 소스 디렉터리 | 데스크톱과 함께 웹 플로팅 스니핑 및 일괄 전송 사용 | [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip) |
| **Android APK** | 브라우저, 도구 상자, 하드웨어 믹싱을 포함한 네이티브 Kotlin 패키지 | 모바일 독립 스니핑, 형식 변환, 다운로드 중 재생, 앨범 내보내기 | [StarStream-Android-v3.4.2.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk) |

---

<a id="features"></a>
## ⚡ 핵심 아키텍처

| 기능 | StarStream Pro 구현 |
|---|---|
| **전 프로토콜 네트워크 캡처** | 미디어 요소와 비동기 네트워크 요청에 깊이 개입; 암호화 HLS 세그먼트, 분리된 DASH 오디오/비디오, 대용량 파일의 중단점 분할 지원 |
| **표준 MP4 자동 생성** | 데스크톱은 FFmpeg, Android는 `FFmpegKit`와 네이티브 폴백 엔진을 사용해 음향 시간축을 자동 정렬하고 무손실 믹싱 |
| **방지핫링크 환경 일치** | Referer, Cookie, User-Agent, 프록시 채널을 브라우저 재생 컨텍스트에서 상속해 노드 차이로 인한 403을 줄임 |
| **선택적 화질 향상(기본 꺼짐)** | 로컬 선명화 또는 오픈소스 초해상도 알고리즘을 수동으로 활성화; 클라우드 제한 없이 로컬에서 실행 |
| **전체 오픈소스 투명성** | 데스크톱, 브라우저 확장, Android 소스 공개; 유료 기능, 광고, 강제 번들링 없음 |

---

<a id="extension"></a>
## 🧩 브라우저 확장 프로그램 설치

1. [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip)을 다운로드해 압축을 풀거나, 리포지토리의 [m3u8-sniffer-extension/](m3u8-sniffer-extension/) 디렉터리를 직접 사용합니다.
2. 현대적인 브라우저의 확장 프로그램 관리 페이지를 열고 우측 상단 **개발자 모드**를 켭니다.
3. **압축 해제된 확장 프로그램 로드**를 클릭하고 `m3u8-sniffer-extension` 폴더를 선택한 뒤 도구모음에 고정합니다.

---

## 🚀 소스에서 빌드

### 데스크톱 클라이언트 (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android 클라이언트 (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ 자주 묻는 질문

<details>
<summary><b>1. 왜 데스크톱 클라이언트는 브라우저 확장 프로그램과 함께 사용해야 하나요?</b></summary>
<p>확장 프로그램은 실제 미디어 스트림, 에피소드 메뉴, 로그인 및 방지핫링크 자격 증명을 실시간으로 감지합니다. 데스크톱은 고동시성 분할 다운로드와 FFmpeg 무손실 믹싱에 집중합니다. 두 프로그램은 로컬 포트 <code>18910</code>으로 통신하며, 확장 프로그램의 “명령 복사”로 터미널에서 다운로드 엔진을 직접 실행할 수도 있습니다.</p>
</details>

<details>
<summary><b>2. 일부 영상은 브라우저와 같은 프록시를 사용해야 하는 이유는?</b></summary>
<p>많은 스트리밍 서비스가 세그먼트 접근 권한을 웹 요청 시점의 출발 IP에 연결합니다. 확장 프로그램 기본값인 “브라우저 프록시 자동 일치”를 사용하면 다운로더 경로를 브라우저와 완전히 맞춰 403이나 세그먼트 시간 초과를 해결할 수 있습니다.</p>
</details>

<details>
<summary><b>3. 모바일 다운로드 화질과 소리는 어떻게 보장되나요?</b></summary>
<p>Android에는 파싱 및 네이티브 하드웨어 믹싱 엔진이 내장되어 있으며, 기기와 호환성이 가장 좋은 AAC 트랙을 우선 선택하고 독립 HLS 오디오 매니페스트도 분석합니다. 대용량 영상을 다운로드하는 중에는 “다운로드 중 재생”으로 즉시 화면과 소리를 확인할 수 있습니다.</p>
</details>

---

## ☕ 저자 지원

**StarStream Pro**가 시간을 절약해 준다면 리포지토리에 ⭐를 눌러 주시거나 Alipay/WeChat Pay로 커피를 후원해 주세요.

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="Alipay QR 코드">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="WeChat Pay QR 코드">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ 면책 조항

이 프로젝트는 스트리밍 프로토콜 분석, 멀티스레드 네트워크 스케줄링, 크로스플랫폼 UI 엔지니어링을 위한 오픈소스 학습 및 연구 예시입니다. 저작권이 보호되는 오디오/비디오 콘텐츠를 제공, 호스팅, 배포하지 않습니다. 사용자는 해당 국가 및 지역의 법률을 준수하고 저작권자 권리를 존중하며, 다운로드 내용을 합법적인 개인 백업과 기술 테스트로만 사용해야 합니다. 상업적 이익이나 무단 재배포는 금지되며, 부적절한 사용으로 인한 모든 법적 책임은 사용자 본인에게 있습니다.

---

## 📬 연락처 및 감사

- **개발자**: `xuewexin`
- **저장소**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **이메일**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **감사**: [FFmpeg](https://ffmpeg.org/) 및 [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). 본 프로젝트는 [MIT License](LICENSE)를 따릅니다.
