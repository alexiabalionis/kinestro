<p align="center"><img src="docs/banner.svg" alt="kinestro: move your Mac's windows with your bare hands, using an old Xbox 360 Kinect" width="100%"></p>

<p align="center">
  <a href="https://github.com/alexiabalionis/kinestro/actions/workflows/test.yml"><img src="https://github.com/alexiabalionis/kinestro/actions/workflows/test.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/macOS-Apple%20Silicon-7cc4a0" alt="macOS, Apple Silicon">
  <img src="https://img.shields.io/badge/Kinect-Xbox%20360-7cc4a0" alt="Xbox 360 Kinect">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-7cc4a0" alt="Apache 2.0 license"></a>
</p>

<p align="center">
  <a href="#-hand-moves">Hand moves</a> ·
  <a href="#-set-it-up">Set it up</a> ·
  <a href="#-something-went-wrong">Help</a> ·
  <a href="#-privacy">Privacy</a> ·
  <a href="#-em-português">Português</a>
</p>

Got an old Kinect in a drawer? Plug it into your Mac and:

- 🖐️ **Use your hand as a mouse.** Point, click, drag, and throw windows from one screen to another.
- 🌈 **See in depth.** Watch the room in colors that show how far away everything is.
- 🙂 **Be followed.** The camera tilts by itself to keep your face in view.
- 🔊 **See where sound comes from.** Clap, and a line points at you.

Everything happens on your own Mac. No account, no cloud.

## ✋ Hand moves

| | Do this | And this happens |
|:-:|---|---|
| <img src="docs/move.svg" width="170" alt="Open hand moving"> | **Move your open hand** | The cursor follows, across all your screens |
| <img src="docs/pinch.svg" width="170" alt="Thumb and index finger touching"> | **Touch thumb and index finger** | Click. Twice quickly to double-click, or keep them closed and move to drag |
| <img src="docs/grab.svg" width="170" alt="Closed fist holding a window"> | **Close your fist** | Grabs the window under the cursor. Move to drag it, open your hand to let go |
| <img src="docs/throw.svg" width="170" alt="Closed fist swiping up toward another screen"> | **Fist + quick swipe**, like shooing a fly | Throws the window to the screen on that side. No screen there? Left and right fill half the screen, up fills it all |

> [!TIP]
> **Want your mouse back? Just use it.** The moment you touch the real mouse, your hand stops controlling it. Hand control is also off every time you start.

## 🧰 What you need

- **An Xbox 360 Kinect** with the adapter that has a USB plug and a wall plug. The newer Xbox One Kinect won't work.
- **A Mac.** It was tested on one with an Apple chip (M1 or newer).
- **Chrome** to open the page.
- No programming. You'll copy and paste a few lines.

## 🚀 Set it up

You'll paste a few lines into **Terminal**, an app that is already on your Mac. Press <kbd>⌘</kbd> <kbd>Space</kbd>, type `Terminal` and press <kbd>Return</kbd>. Paste one step at a time and wait for it to finish.

**1. Install Homebrew**, which installs free software. Follow the instructions on [brew.sh](https://brew.sh). Skip this if you already have it.

**2. Install what the Kinect needs:**

```sh
brew install libfreenect python git
```

**3. Download kinestro and prepare it:**

```sh
git clone https://github.com/alexiabalionis/kinestro.git
cd kinestro
make setup
```

**4. Plug in the Kinect** (USB and wall plug) and start:

```sh
make run
```

**5. Open <http://127.0.0.1:8765> in Chrome.** You should see yourself. 🎉

To stop, go back to Terminal and press <kbd>Control</kbd> <kbd>C</kbd>. Next time, you only need `cd kinestro` and `make run`.

### Turn on hand control

1. On your Mac, open **System Settings > Privacy & Security > Accessibility** and switch on **Terminal**.
2. Stop and start kinestro again.
3. On the page, tick **Control mouse** or press <kbd>M</kbd>, and raise your hand.

> [!NOTE]
> That permission lets anything you start from Terminal control your Mac. Switch it off when you're not using hand control.

<details>
<summary><b>Optional: turn on the microphones</b></summary>
<br>

The Kinect's microphones need a file made by Microsoft that we can't include. This gets it from an official Xbox 360 update:

```sh
python3 "$(brew --prefix libfreenect)/share/fwfetcher.py"
mkdir -p ~/.libfreenect && mv audios.bin ~/.libfreenect/
```

Then stop and start kinestro. If the sound line points the wrong way, tick **Swap left/right**.

</details>

## 🛟 Something went wrong?

<details>
<summary><b>It says the Kinect connection closed</b></summary>
<br>

Check that both the USB and the wall plug are connected and that no other program is using the Kinect. Then run `make run` again.
</details>

<details>
<summary><b>The cursor doesn't follow my hand</b></summary>
<br>

- Is **Control mouse** ticked? It turns off every time you start.
- Read the message in the **Hand** panel. It tells you if macOS is blocking it.
- Tick **Show face and screen areas**. Your hand has to be inside the dashed boxes: each one is a screen.
- Turn on a light. The Kinect sees badly in the dark.
</details>

<details>
<summary><b>The cursor is too fast, or hard to aim</b></summary>
<br>

Lower **Speed** in the Hand panel. Your hand will travel farther and aim better.
</details>

<details>
<summary><b>A window won't move</b></summary>
<br>

Fullscreen windows can't be grabbed. Leave full screen first.
</details>

<details>
<summary><b>The depth picture is black where I am</b></summary>
<br>

You're too close. The Kinect can't measure anything nearer than about half a meter (20 inches).
</details>

<details>
<summary><b>The microphones take a while</b></summary>
<br>

They often need a couple of tries. kinestro keeps trying by itself; give it half a minute.
</details>

## 🔒 Privacy

- Video and sound **stay on your Mac** and are never saved.
- The internet is only used to install, and to get the optional microphone file.
- Other computers and websites can't open the page. Programs already running on your Mac can, while kinestro is on.

## 🤓 For the curious

<details>
<summary><b>How it works</b></summary>
<br>

```mermaid
flowchart LR
  K[Kinect] --> B[bridge.c<br>color, depth, tilt] --> S[server.py]
  K --> M[mic.c<br>sound level and direction] --> S
  S <--> P[index.html<br>the page, face tracking]
  S <--> H[hand.py<br>hand tracking, gestures] --> W[windows.py] --> A[Your Mac's windows]
  H --> C[Mouse]
```

- The code is in `kinect/` (C programs), `kinestro/` (Python) and `web/` (the page). Tests are in `tests/`.
- The C programs talk to the Kinect through [libfreenect](https://github.com/OpenKinect/libfreenect). Sound runs in its own process, because sharing the USB loop with video froze it.
- Faces and hands are found by Google's [MediaPipe](https://ai.google.dev/edge/mediapipe/solutions/guide) models, running locally.
- Hand tracking runs outside the browser, so it keeps working while the page is hidden. The cursor glides at 120 steps per second between the camera's 30 pictures.
- Windows are moved through the macOS Accessibility API.
- `make test` runs the tests. They need neither a Kinect nor a Mac.
</details>

Tried it on another Mac or Kinect? [Tell us how it went](https://github.com/alexiabalionis/kinestro/issues). So far it has only been tested on one of each.

## 🇧🇷 Em português

Tem um Kinect de Xbox 360 parado na gaveta? Ligue no Mac e use a mão como mouse:

- **Mão aberta:** move o cursor.
- **Encostar polegar e indicador:** clica. Mantenha encostados e mova para arrastar.
- **Fechar o punho:** agarra a janela. Mova para arrastar, abra a mão para soltar.
- **Punho e um tapa rápido para o lado:** joga a janela para a outra tela.

Para instalar, siga os passos de [Set it up](#-set-it-up): os comandos são os mesmos. Depois abra <http://127.0.0.1:8765> no Chrome e aperte <kbd>M</kbd> para ligar a mão. Quer o mouse de volta? É só mexer nele. O vídeo e o som não saem do seu Mac.

## License

Free to use and change under [Apache 2.0](LICENSE). Credits for other people's work are in [NOTICE](NOTICE). This is a fan project, not affiliated with Microsoft.
