# Créditos de mídia

## Vídeos — Pexels

Todos sob a [licença Pexels](https://www.pexels.com/license/): gratuitos para uso
comercial e não comercial, sem atribuição obrigatória. A atribuição é registrada
por transparência — o produto é sobre proveniência, e a mídia segue a mesma
disciplina dos dados.

| Arquivo | Original | Autor | Áudio | Licença |
|---|---|---|---|---|
| `turbina.mp4` | [Close up of a wind turbine](https://www.pexels.com/video/close-up-of-a-wind-turbine-9403173/) (9403173) | Steve B | faixa muda | Pexels Free |
| `wind-sunset.mp4` | [Scenic view of wind turbines at sunset](https://www.pexels.com/video/scenic-view-of-wind-turbines-at-sunset-37606002/) (37606002) | Kleison Leopoldino | não | Pexels Free |
| `subestacao.mp4` | [Aerial view of large electrical substation](https://www.pexels.com/video/aerial-view-of-large-electrical-substation-30915329/) (30915329) | Toàn BDS | não | Pexels Free |
| `sala-controle.mp4` | [High-tech control room in action](https://www.pexels.com/video/high-tech-control-room-in-action-38779108/) (38779108) | Kiwi and Camera | não | Pexels Free |
| `inner-energy.mp4` | [Grasses and wind turbines under clear sky](https://www.pexels.com/video/grasses-and-wind-turbines-under-clear-sky-12925940/) (12925940) | Olga Khuzhakhmetova | não | Pexels Free |
| `digital-grid.mp4` | [Futuristic digital grid with dynamic flow](https://www.pexels.com/video/futuristic-digital-grid-with-dynamic-flow-34645139/) (34645139) | Chandresh Uike | não | Pexels Free |

## Sobre o áudio — o achado que redefiniu o controle

`turbina.mp4` é o **único** arquivo com faixa de áudio. Ela existe e decodifica
(AAC 48 kHz estéreo), mas a medição mostra o problema:

```
$ ffmpeg -i turbina.mp4 -af volumedetect -f null NUL
mean_volume: -91.0 dB
max_volume:  -91.0 dB
```

**-91 dB é silêncio digital absoluto.** O mesmo resultado aparece no arquivo
original baixado do Pexels (`9403173-uhd_2560_1440_25fps.mp4`), o que descarta
erro de compressão: a fonte é muda.

Todos os outros cinco vídeos **não têm faixa de áudio**.

Consequência: nenhuma das mídias aprovadas tem som audível. Ajustar `volume`,
`muted` ou a ordem de `play()` não cria áudio que o arquivo não contém.

Por isso o controle de áudio **não aparece** na interface. Apresentar um botão
que promete som sobre uma faixa muda seria a simulação que o produto recusa nos
dados — e foi exatamente o motivo pelo qual o MONOLITH removeu seus toggles de
som.

O `AudioService` permanece completo (volume, mudo/desmudo, uma trilha por vez).
Quando uma mídia com som real for aprovada, basta marcar `temAudio: true`.

**Nenhuma trilha artificial foi adicionada.** Música apresentada como áudio da
captura seria falsificação de proveniência.

### Processo de otimização

Originais somavam ~292 MB. Resultado: **5,38 MB** em 19 arquivos.

| Arquivo | Resolução | Duração | Codec | Tamanho |
|---|---|---|---|---|
| `turbina.mp4` | 1440×810 | 12 s | H.264 CRF 26 | 632 KB |
| `wind-sunset.mp4` | 1440×810 | 10 s | H.264 CRF 29 | 599 KB |
| `subestacao.mp4` | 1280×720 | 8 s | H.264 CRF 32 | 1.757 KB |
| `sala-controle.mp4` | 1280×720 | 8 s | H.264 CRF 30 | 227 KB |
| `inner-energy.mp4` | 1600×670 | 7 s | H.264 CRF 28 | 596 KB |
| `digital-grid.mp4` | 1440×810 | 8 s | H.264 CRF 31 | 803 KB |

Posters JPEG com recorte desktop e mobile onde aplicável.

### Comandos usados

```bash
# Vídeo padrão 16:9
ffmpeg -ss 4 -i original.mp4 -t 10 \
  -vf "scale=1440:810:force_original_aspect_ratio=increase,crop=1440:810,fps=25" \
  -c:v libx264 -preset slow -crf 29 -an -movflags +faststart saida.mp4

# Inner Energy — recorte panorâmico 2.39:1
ffmpeg -i original.mp4 -t 7 \
  -vf "scale=1600:900:force_original_aspect_ratio=increase,crop=1600:670,fps=25" \
  -c:v libx264 -preset slow -crf 28 -an -movflags +faststart inner-energy.mp4

# Posters
ffmpeg -ss 3 -i video.mp4 -frames:v 1 -vf "scale=1280:720" -q:v 5 poster.jpg
ffmpeg -ss 3 -i video.mp4 -frames:v 1 -vf "crop=ih*0.8:ih,scale=720:900" -q:v 6 poster-mobile.jpg
```

`-movflags +faststart` move o índice para o início, permitindo reprodução
progressiva.

### Hospedagem

Todos os arquivos estão em `public/assets/midia/` e são servidos **pelo próprio
projeto**. Não há dependência de URL do Pexels em tempo de execução. A única
referência remota é a atribuição acima, que é texto.

### Mapa de uso

| Vídeo | Onde aparece |
|---|---|
| `turbina.mp4` | Hero |
| `wind-sunset.mp4` | Capítulo 01 — Wind Energy |
| `subestacao.mp4` | Capítulo 02 — Energy Infrastructure |
| `sala-controle.mp4` | Capítulo 03 — Energy Intelligence |
| `inner-energy.mp4` | Seção Inner Energy |
| `digital-grid.mp4` | Transição Digital Grid |

O Hero e o capítulo Wind Energy usam **arquivos diferentes** desde a V2.2.
Antes compartilhavam `turbina.mp4`, o que tornava as duas seções visualmente
repetitivas.
