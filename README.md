# kinect-ui

See through an Xbox 360 Kinect on a Mac, and control the Mac with your hand.

A local web page shows the Kinect's color and depth video, tracks your face, points at whoever is making noise, and tilts the camera. A separate hand tracker moves the mouse, clicks, and drags or throws windows between screens.

*[Resumo em português](#em-português)*

## What you need

- An Xbox 360 Kinect (v1) with the USB and power adapter. The Xbox One Kinect (v2) will not work.
- A Mac with [Homebrew](https://brew.sh), Xcode command line tools and Python 3.12 or newer.
- Chrome. Other browsers are untested.

It has been tested on one Apple Silicon Mac with one Kinect. Reports from other setups are welcome.

## Install

    brew install libfreenect
    make setup    # builds the C programs, creates ./venv, downloads Google's face and hand models (12 MB)
    make run      # http://127.0.0.1:8765

**Microphones (optional).** They need Microsoft's firmware, which can't be shipped here. libfreenect has a script that extracts it from an Xbox 360 system update:

    python3 "$(brew --prefix libfreenect)/share/fwfetcher.py"
    mkdir -p ~/.libfreenect && mv audios.bin ~/.libfreenect/

**Mouse control (optional).** macOS asks for permission: System Settings > Privacy & Security > Accessibility, and allow the terminal you run it from. That lets anything started from that terminal control the Mac, so remove it when you no longer need it.

## Hand control

Off at every start. Turn it on with **Control mouse** or the **M** key, and raise one hand.

| Gesture | Effect |
|---|---|
| Move the hand | Moves the cursor, across all your screens |
| Pinch | Click (two quick pinches: double-click) |
| Pinch and move | Drag |
| Close the fist | Grab the window under the cursor, anywhere on it |
| Fist, move | Drag the window |
| Fist, quick swipe | Throw the window to the screen on that side. With no screen there: left or right half, or up to fill |

**To take back control, move or click the real mouse.** The hand pauses until 1.5 s after you stop. A hand resting on your lap or desk is ignored.

## The page

- **Depth bar:** the color legend and the near/far range in one. Hover the image to read a distance.
- **Tilt:** drag, or use ↑ ↓ and 0. **Follow me** tilts the camera to keep your face in view.
- **Sensitivity:** how easily faces are found and how soon Follow me reacts. In a quick test 7 kept the face better than 10.
- **Sound:** microphone levels and direction. If it points the wrong way, use *Swap left/right*.

## Privacy and security

Video, audio and tracking stay on your Mac. The page and the models are local; only `make setup` and the firmware script use the network. The server listens on 127.0.0.1 and refuses requests that don't come from its own page, but any program running on your Mac can still reach it while it is on.

## Known problems

- Started again right after stopping, the Kinect may not answer at first. The program retries for about 10 seconds; if that fails, run it again.
- Only one program can use the Kinect at a time.
- Depth doesn't work closer than about 0.5 m.
- The microphones often need a restart or two at launch. The server does that by itself.
- Fullscreen windows can't be grabbed.

## How it works

| File | Role |
|---|---|
| `bridge.c` | Reads color, depth and tilt through libfreenect |
| `mic.c` | Microphone levels and direction. A separate process, because sharing the USB loop with video froze the audio |
| `server.py` | Runs the others and serves the page (standard library only) |
| `hand.py` | Hand tracking and gestures. Runs outside the browser, so it works while the page is hidden |
| `windows.py` | Moves windows through the macOS Accessibility API |
| `index.html` | The page, including face tracking with MediaPipe |

`make test` runs the tests. They need neither a Kinect nor a Mac.

## Em português

Veja pelo Kinect do Xbox 360 no Mac e controle o computador com a mão: mover o cursor, clicar com pinch, arrastar janelas com o punho fechado e jogá-las de uma tela para outra com um swipe. Instale com `brew install libfreenect`, `make setup` e `make run`, e abra http://127.0.0.1:8765. O controle do mouse começa desligado (tecla **M**) e pausa quando você mexe no mouse de verdade. O vídeo e o áudio não saem do seu Mac.

## License

[Apache 2.0](LICENSE). Third-party parts are listed in [NOTICE](NOTICE).
