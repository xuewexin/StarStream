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

# StarStream Pro — Sniffer e Downloader de Mídia Tudo-em-Um

**Extensão multiplataforma para detecção inteligente de áudio, vídeo e arquivos na web · Cliente desktop multithread de nível industrial · Aplicativo Android nativo com mixagem por hardware**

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
    <img src="https://img.shields.io/badge/Pacote_Portátil-StarStream_v3.4.2_Portable.zip-2563eb?style=for-the-badge" alt="Baixar pacote portátil">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe">
    <img src="https://img.shields.io/badge/Programa_Independente-StarStream.exe-059669?style=for-the-badge" alt="Baixar executável independente">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip">
    <img src="https://img.shields.io/badge/Extensão_Sniffer-Extension_v3.4.2.zip-7c3aed?style=for-the-badge" alt="Baixar extensão do navegador">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk">
    <img src="https://img.shields.io/badge/APK_Android-StarStream--Android--v3.4.2.apk-0284c7?style=for-the-badge" alt="Baixar APK do Android">
  </a>
</p>

> [!IMPORTANT]
> ### Experiência unificada no desktop, na extensão e no Android (`v3.4.2`)
> - **Novidades da v3.4.2**: Temas claro/escuro unificados nas 3 plataformas, extração e mesclagem de danmaku, pré-visualização com transcodificação FFmpeg em tempo real, seleção/desmarcação em lote, cartão de análise móvel unificado, download sem marca d’água e captura adaptativa dupla aprimorada.
> - **Extensão sniffer para navegador (Manifest V3)**: captura fluxos reais HLS (M3U8), DASH (MPD) e MP4. Inclui um **central de regras de sites e prioridades múltiplas**, que aprende padrões de títulos DOM e posições de fluxos, permite fixar/excluir domínios inteiros e sincroniza bidirecionalmente com o desktop. Também oferece seleção e remoção de segmentos publicitários M3U8 e uma cápsula flutuante de download.
> - **Cliente desktop (PyQt5 + N_m3u8DL-RE + FFmpeg)**: download por blocos multithread de nível industrial, mixagem sem perdas de áudio e vídeo em MP4, descriptografia AES-128, edição completa de tarefas (renomear, proxy, formato, interruptores de token e reparo de segmentos ausentes), pré-visualização de segmentos M3U8 para remover anúncios e guia interativo passo a passo.
> - **Cliente Android (Kotlin nativo + FFmpegKit)**: navegador sniffer minimalista em modo incógnito/múltiplos núcleos, busca em tempo real na lista de downloads, **caixa de ferramentas multimídia completa** (conversão e renomeação, varredura de 27 formatos no dispositivo com ordenação e metadados, caminhos personalizados compartilhados e varredura por pasta, descriptografia local de M3U8/segmentos antes da fusão e exportação para a galeria), reprodução durante o download e pré-visualização com player externo.

<p align="center">
  <a href="#showcase">Capturas</a> •
  <a href="#download">Downloads</a> •
  <a href="#features">Recursos</a> •
  <a href="#android">Android</a> •
  <a href="#extension">Extensão</a> •
  <a href="#faq">Perguntas</a>
</p>

</div>

---

<a id="why"></a>
## 💡 Por que escolher o StarStream Pro?

| Problema comum de download | Solução do StarStream Pro |
|---|---|
| O player oculta resoluções e URLs reais dos segmentos | Analisa manifestos Master M3U8 e DASH e exibe qualidades como 4K, 1080P e 720P |
| Fluxos separados de áudio e vídeo resultam em vídeo sem som | Captura e associa a faixa de áudio mais compatível e faz a mixagem local em um MP4 padrão |
| Clicar episódio por episódio em cursos e séries é trabalhoso | A varredura de episódios e o crawl em lote nomeiam e arquivam automaticamente em pastas ordenadas |
| A proteção anti-hotlink rigorosa causa erros 403 | Extrai `Referer`, `Cookie` e `User-Agent` do navegador e os alinha à saída do proxy ativo |
| Pré-visualizar vídeos grandes durante o download no celular é lento | Um proxy de buffer local em `127.0.0.1` lê instantaneamente os segmentos já gravados e permite assistir enquanto baixa |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 Demonstração do aplicativo

### 🖥️ Capturas do desktop

> Interface escura e uniforme: centro de downloads, cápsula flutuante web, painel da extensão, configurações de concorrência, caixa de ferramentas FFmpeg e aprimoramento global de qualidade.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>Centro principal de downloads</b><br>
<sub>Progresso, velocidade e tempo restante em uma tela, com status do motor em tempo real</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="Centro de downloads do StarStream">
</td>
<td width="50%" align="center" valign="top">
<b>Cápsula flutuante web · Envio com um clique</b><br>
<sub>Detecta qualidade e duração do M3U8; suporta velocidade, acompanhamento de proxy e envio com um clique</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Cápsula flutuante do sniffer web">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Painel da extensão do navegador</b><br>
<sub>Lista todos os fluxos de mídia da página; reconhece segmentos criptografados e permite download e pré-visualização</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="Painel da extensão sniffer">
</td>
<td width="50%" align="center" valign="top">
<b>Concorrência e portas</b><br>
<sub>Tarefas/threads, porta de escuta, limpeza automática de segmentos e filtro de anúncios em um só lugar</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="Configurações de concorrência e porta">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Caixa de ferramentas multimídia FFmpeg</b><br>
<sub>Conversão de formatos, mixagem de áudio/vídeo, extração de áudio e corte sem perdas</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="Caixa de ferramentas FFmpeg">
</td>
<td width="50%" align="center" valign="top">
<b>Configurações globais · Caminhos e qualidade</b><br>
<sub>Pastas de download/segmentos, detecção do motor, remux automático e aprimoramento por super-resolução</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="Configurações globais e aprimoramento de qualidade">
</td>
</tr>
</table>

### 📱 Capturas do Android

> Cliente Kotlin nativo com navegador sniffer minimalista, lista de downloads em tempo real e pré-visualização local.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Navegador minimalista do Android">
<b>Navegador minimalista StarStream</b><br>
<sub>Troca de núcleo, atualização de identidade e entrada limpa para mídia</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Lista de downloads do Android">
<b>Lista de downloads · Assistir enquanto baixa</b><br>
<sub>Progresso, velocidade e tamanho em uma tela</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Player de pré-visualização do Android">
<b>Player local · Pré-visualização online</b><br>
<sub>Abre instantaneamente os segmentos gravados; suporta velocidade e tela cheia</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Recursos do Android

O código-fonte nativo do Android está em [android_app/](android_app/), e os pacotes compilados estão disponíveis nos Releases:

- **Navegador incógnito e multimúltiplos núcleos**: página inicial limpa sem anúncios, alternância de navegação privada, vários presets de núcleos desktop/mobile e atualização de identidade com um toque. Pastas de favoritos recolhíveis, histórico persistente e restauração de todas as abas.
- **Caixa de ferramentas multimídia avançada (`ToolboxActivity`)**:
  - **Conversão + renomeação sincronizada**: o `FFmpegKit` suporta MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC e outros formatos, com nomes de saída personalizados e exportação para a galeria.
  - **Varredura de formatos, ordenação e metadados**: cobre 27 formatos de vídeo, diretórios de download do navegador e caches locais; ordena por tempo/nome/tamanho e exibe caminho, duração e resolução.
  - **Caminhos personalizados, varredura por pasta e descriptografia/fusão**: um componente compartilhado de caminho é usado para varredura e limpeza de cache; detecta automaticamente `.m3u8` e diretórios de segmentos, descriptografa AES-128 antes da fusão e permite renomear e converter.
- **Gerenciamento completo de tarefas, busca e regras**: busca em tempo real, segmentos não baixados e erros, alteração de título/proxy/formato, atualização de token e remoção de anúncios globais ou por tarefa, reparo de segmentos ausentes, regras de site e múltiplas prioridades de vídeo.
- **Assistir enquanto baixa e concorrência flexível**: proxy HTTP local anti-hotlink, pré-visualização com player externo, guia interativo e seleção de armazenamento SAF.

---

<a id="download"></a>
## 📦 Releases e downloads

| Release | Componentes | Ideal para | Link |
|---|---|---|---|
| **Pacote portátil completo do desktop** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + documentação | **Recomendado para usuários sem ambiente configurado**; extrair e executar | [StarStream_v3.4.2_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_v3.4.2_Portable.zip) |
| **Executável independente do desktop** | Arquivo único com detecção automática do motor local | Usuários que já têm `FFmpeg`; executar em uma pasta vazia separada | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe) |
| **Pacote da extensão do navegador** | Diretório de extensão Manifest V3 | Uso junto ao desktop para sniffer flutuante e envio em lote | [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip) |
| **APK do Android** | Pacote Kotlin nativo com navegador, ferramentas e mixagem por hardware | Sniffer móvel independente, conversão, assistir enquanto baixa e exportação | [StarStream-Android-v3.4.2.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk) |

---

<a id="features"></a>
## ⚡ Destaques da arquitetura

| Capacidade | Implementação no StarStream Pro |
|---|---|
| **Captura de rede multiprotocolo** | Integração profunda com elementos de mídia e requisições assíncronas; segmentos HLS criptografados, áudio/vídeo DASH separados e download por blocos retomável |
| **MP4 padrão automatizado** | FFmpeg no desktop, `FFmpegKit` com fallback nativo no Android; mixagem sem perdas e alinhamento automático da linha do tempo de áudio/vídeo |
| **Alinhamento anti-hotlink** | Herda Referer, Cookie, User-Agent e canal de proxy do contexto de reprodução do navegador, reduzindo rejeições 403 entre nós |
| **Melhoria opcional de qualidade (desligada por padrão)** | Nitidez local ou super-resolução de código aberto; processamento totalmente local, sem limites na nuvem |
| **Código aberto e transparente** | Código público do desktop, da extensão e do Android; sem recursos pagos, anúncios ou vínculo forçado |

---

<a id="extension"></a>
## 🧩 Instalação da extensão

1. Baixe e extraia [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip) ou use diretamente o diretório [m3u8-sniffer-extension/](m3u8-sniffer-extension/).
2. Abra a página de extensões do navegador e ative o **modo desenvolvedor**.
3. Clique em **Carregar extensão sem empacotamento**, selecione a pasta `m3u8-sniffer-extension` e fixe-a na barra de ferramentas.

---

## 🚀 Compilar a partir do código-fonte

### Cliente desktop (Python)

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
## ❓ Perguntas frequentes

<details>
<summary><b>1. Por que o cliente desktop precisa da extensão do navegador?</b></summary>
<p>A extensão detecta em tempo real os fluxos reais, menus de episódios e credenciais de login/anti-hotlink. O desktop se concentra em downloads por blocos de alta concorrência e mixagem sem perdas com FFmpeg. Eles se comunicam pela porta local <code>18910</code>; também é possível copiar o comando na extensão para usar o motor diretamente no terminal.</p>
</details>

<details>
<summary><b>2. Por que alguns vídeos precisam do mesmo proxy do navegador?</b></summary>
<p>Muitos serviços vinculam o acesso aos segmentos ao IP de saída da requisição web. A correspondência automática do proxy do navegador alinha o downloader ao navegador e ajuda a resolver erros 403 e tempos limite de segmentos.</p>
</details>

<details>
<summary><b>3. Como a qualidade e o áudio são garantidos no Android?</b></summary>
<p>O Android inclui motores de análise e mixagem por hardware, prioriza faixas AAC compatíveis e pode analisar manifestos de áudio HLS independentes. Durante o download de vídeos grandes, “assistir enquanto baixa” permite verificar imagem e som assim que os segmentos estiverem disponíveis.</p>
</details>

---

## ☕ Apoie o autor

Se o **StarStream Pro** economizou seu tempo, deixe uma ⭐ ou compre um café para o autor via Alipay/WeChat Pay:

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="QR code do Alipay">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="QR code do WeChat Pay">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ Aviso legal

Este projeto é apenas um exemplo de aprendizagem e pesquisa sobre análise de protocolos de streaming, agendamento de rede multithread e engenharia de UI multiplataforma. Ele não fornece, hospeda ou distribui conteúdo audiovisual protegido por direitos autorais. Os usuários devem cumprir as leis locais, respeitar os direitos dos autores e usar os downloads apenas para backup pessoal legítimo e testes técnicos. O uso comercial ou a redistribuição não autorizada são proibidos; a responsabilidade legal pelo uso indevido é do usuário.

---

## 📬 Contato e agradecimentos

- **Autor**: `xuewexin`
- **Repositório**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **E-mail**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **Agradecimentos**: [FFmpeg](https://ffmpeg.org/) e [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). O projeto é licenciado sob a [MIT License](LICENSE).
