# Building Birdy

Birdy started with one question: can a Raspberry Pi 3 B+ and an inexpensive global shutter camera record fast enough to measure a golf ball? These are the test results, what went wrong, and what is still unproven.

## 1. How fast can it record?

Each mode ran for 60 seconds.

**Stock camera driver**

| Mode | Frames per second | Dropped frames |
|---|---|---|
| 640x400, 8-bit | 289.9 | 0 of 17,419 |
| 640x400, 10-bit | 239.9 | 0 |
| 1280x720, 8-bit, asking for 165 fps | 158.3 | 0 |
| 1280x720, 8-bit, at the listed maximum | 158.5 | 372 |
| 1280x720, 10-bit | 137.3 | 0 |
| 1280x800, 8-bit | 137.8 | 0 |
| 1280x800, 10-bit | 114.8 | 0 |

**OpenFlight's high-speed driver, with capture written in C**

| Mode | Frames per second | Dropped frames |
|---|---|---|
| 320x200 | 591 | 0 (picture comes out inverted at this speed) |
| 640x200 | 534 | 0 of 32,053 |
| 640x400 | 289 | 0 |

Python dropped frames at around 400 fps, so the capture is a small C program that copies each frame into shared memory. Python only handles the page, the trigger and the final sums.

Putting uses 640x400 at about 289 fps. Putts are slow enough that a taller view is worth more than extra speed.

Sending a clip over Wi-Fi took 1.25 s (14.9 MB, middle of ten tries), and every clip arrived intact.

## 2. Reading a putt

1. Birdy waits for a ball to sit still, then watches for it to leave.
2. It keeps the 0.35 s before that moment and the 1.2 s after.
3. It finds the ball's outline in each frame.
4. The floor marker turns picture positions into millimeters on the floor.
5. Speed comes from the first 0.15 s after impact. Direction comes from the path compared with the marker's edge.

OpenFlight's YOLO ball detector was tried on three real clips. The full-size model found the ball in 95 of 95 frames, but was 4 to 8 pixels off. Birdy uses its own circle finder instead, which is quick enough for the Pi and doesn't need a model.

## 3. What went wrong, and the fixes

**Speed read low when the ball rolled toward the camera.** At first only movement across the picture counted. In simulation, a putt angled 40° toward Birdy read 22% slow. Speed is now measured along the floor.

**The lens bends the picture.** Straight putts seemed to curve, and direction was off. The lens was measured from several marker views and checked against the ball's known size, and both gave the same answer. With the correction, one real putt went from 27.7° right with a curve to about 24° right with none.

**Light from above hid half the ball.** Birdy locked onto the bright top and treated it as a smaller ball. The marker tells it how big the ball must look at each spot, so it now matches the whole outline at that size.

**Floor patterns looked like balls.** On real balls, an edge shows around 89 to 97% of the outline. The false finds never passed 79%, so the cutoff sits between them.

**Picking up the ball counted as a putt.** Balls that are lifted or nudged are now ignored.

**Putts were lost when the Pi ran short of memory.** Setting aside space for a clip mid-putt could stall for seconds. That memory is now reserved at startup.

## 4. How accurate is it?

**In simulation, with Birdy's lens:**

| | Average error | Worst error |
|---|---|---|
| Start direction | 0.2° | 0.7° |
| Speed | 0.4% | 1.4% |

This includes runs where the lens values were deliberately slightly wrong. It assumes the ball is followed well and the marker is flat and correctly aimed. At 8 ft, 1° is about 1.7 inches, so lining the marker up carefully matters.

**On recordings from the real camera,** replayed through the current software:

- It found the resting ball in 58 of 60 tries, across six clips.
- It had no false finds in 36 looks at empty floor.
- It read a speed for all five rolls recorded with the marker in view. Two of the five had no direction, because the path wasn't smooth enough to trust.

Those same clips were used to tune the software, so new putts are the fair test.

## 5. Not proven yet

- Speed and direction against a tape measure or another launch monitor
- Real putts since the lens, shaded-ball and automatic brightness changes
- Carpet, dim rooms and real greens
- Starting by itself after a power cut
- Correcting itself after a real bump
- Connecting to OpenFlight

## Next steps

1. Hit a set of measured putts: straight, left and right.
2. Sync with OpenFlight and show the readings in its app.
3. Measure club face metrics for OpenFlight.
