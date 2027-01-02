# Putting Birdy together

Seven steps, one screwdriver and a little glue. The camera and the Raspberry Pi both screw to the front cover, and the back cover closes over them.

*These pictures are renders made from the case design, not photos. The Pi is a simplified model and the lens is a stand-in, so your parts will look a little different.*

![Every part pulled apart: window panel, logo plate, front cover, camera board, Raspberry Pi and back cover](build/0-what-goes-where.png)

## What you need

**Printed parts**, one of each from [`case/STLs`](../case/STLs):

- `Front cover (holds everything).stl`
- `Back cover.stl`
- `Window panel.stl`
- `Logo plate.stl`. To get letters in a second color, print it letters up and change filament at 1.2 mm.

Skip the `previous` folder. Its front cover has camera holes that were too tight.

**Electronics**

- Raspberry Pi 3 B+ and a microSD card
- InnoMaker OV9281 camera (CAM-MIPIOV9281 V2)
- 15-pin to 15-pin camera ribbon cable. The path inside is about 95 mm, so a 150 mm cable works with some slack.
- Micro-USB power supply. The plug has to fit through a 13 x 8.6 mm opening.

**Hardware**

| Where | Screw or nut | How many |
|---|---|---|
| Camera | M2 x 8 mm | 4 |
| Raspberry Pi | M2.5 x 8 mm | 4 |
| Back cover | M2.5 x 12 mm | 4 |
| Tripod mount | 1/4"-20 hex nut, 7/16 in (11.1 mm) across | 1 |

The screws go straight into the plastic, so you don't need inserts. Turn them in slowly and straight, and stop when the part is snug. If one is very tight, back it out and clear the hole by hand with a drill bit: 2 mm for the camera, 2.1 mm for the Pi, 2.6 mm for the back cover.

**Tools:** a small screwdriver that fits your screws, and glue that suits your plastic.

## Before you start

Write Raspberry Pi OS to the microSD card. In Raspberry Pi Imager, set your Wi-Fi and turn on SSH, because the case covers the HDMI port. Keep the Pi unplugged until step 5 is done.

## 1. Glue on the window and logo

![The window panel and logo plate in front of their recesses in the front cover](build/1-window-and-logo.png)

Try both pieces without glue first. The camera hole in the window goes at the top. The window sits about half a millimeter below the front of the case. Use a little glue, and keep it away from the camera hole.

## 2. Drop in the tripod nut

![A hex nut above the six-sided pocket in the bottom of the front cover](build/2-tripod-nut.png)

From the inside, push the nut all the way down into the six-sided pocket. If it's loose, a dab of glue on its outside edge holds it. Keep glue off the thread.

## 3. Screw on the camera

![The camera board lined up with four angled pegs, with its cable connector at the bottom](build/3-camera.png)

Hold the camera with its lens toward the front and its cable connector at the bottom, facing you. Fix it to the four pegs with the M2 x 8 screws. The pegs are angled on purpose, so the camera looks 15° down.

## 4. Screw on the Raspberry Pi

![The Pi lined up with its four posts, with USB and Ethernet at the bottom](build/4-raspberry-pi.png)

**Put the microSD card in first.** The case has no opening for it. The USB and Ethernet ports point down, and the power port lines up with the opening in the side. Use the four M2.5 x 8 screws.

## 5. Connect the camera cable

![The ribbon cable running from the camera down to the CAMERA connector on the Pi](build/5-camera-cable.png)

With the Pi unplugged:

1. Find the connector marked **CAMERA**, between the HDMI port and the audio jack. The similar one at the microSD end is for a screen.
2. Lift its clip, push the cable in straight with the **blue side toward the USB ports** and the metal contacts toward HDMI, then press the clip down.
3. Connect the other end to the camera. The metal contacts on the cable must touch the contacts inside the connector.
4. Fold any slack flat, without sharp creases.

**Test it before you close the case.** Follow [Setup in the README](../README.md#setup) until you see a live picture. If it's blurry, turn the lens gently until the floor at the distance you'll use is sharp.

Then shut the Pi down and unplug it.

## 6. Close the case

![The back cover lined up behind the front cover, with four screws](build/6-close-the-case.png)

The large cable opening goes at the bottom. Slide the back cover's thin lips inside the front cover, and check that the ribbon cable isn't pinched. The covers should meet without force. Then put in the four M2.5 x 12 screws.

## 7. Power and tripod

![The finished Birdy from the front, and from the back with power and a tripod screw](build/7-finished.png)

Plug the power in through the side, and screw a standard 1/4"-20 tripod into the bottom. Hand tight is enough.

Next: [take a putt](../README.md#taking-a-putt).

## Swapping in real photos

Save your photo over the picture with the same name in `docs/build/`, and it shows up here. Once they're all photos, remove the note about renders at the top.
