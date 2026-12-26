# Knob della simulazione

Generato da `scripts/knobs.py`: non modificare a mano. I valori stanno nei file indicati
(campi PROTO o costanti), qui sono solo raccolti. Come misurarli sul robot vero:
[`TARATURA.md`](TARATURA.md), sezione indicata nell'ultima colonna.

## Mondo: passo di simulazione e contatti (in ogni mondo, `RCJWorldInfo { ... }`)

File: `protos/RCJWorldInfo.proto`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `basicTimeStep` | `4` | SPEC §5: ms, 250 Hz. | Simulazione e arbitro |
| `randomSeed` | `0` | SPEC §7: same seed, same run. | Simulazione e arbitro |
| `ballCarpetFriction` | `0.5` | SPEC §3: Coulomb friction ball-carpet. | Palla |
| `ballRollingFriction` | `0.0011` | SPEC §3: rho in m, c_rr 0.05 x r 21.35 mm. | Palla |
| `ballCarpetBounce` | `0.2` | SPEC §3: restitution on the carpet. | Palla |
| `ballWallFriction` | `0.3` | SPEC §3: Coulomb friction ball-wall/goal. | Palla |
| `ballWallBounce` | `0.6` | SPEC §3: restitution on walls and goals. | Palla |
| `wheelCarpetFriction` | `1.0` | SPEC §4.1: omni wheel grip along the rolling direction. | Trazione |
| `wheelLateralFriction` | `0` | SPEC §4.1: omni wheel along the axle (rollers). | Trazione |
| `robotFriction` | `0.3` | Robot body against walls, goals, robots, ball, carpet. | Urti e campo |
| `robotBounce` | `0.1` | Restitution of the robot body against walls and robots. | Urti e campo |
| `ballRobotBounce` | `0.1` | Restitution of the ball on the robot body (bumper). | Palla |
| `ballKickerBounce` | `0.5` | SPEC §4.3: restitution of the ball on the kicker plate. | Kicker |
| `ballDribblerFriction` | `1.5` | SPEC §4.3: Coulomb friction ball-dribbler roller (silicone). | Dribbler |

## Robot (in ogni robot, `IcaroRobot { ... }`)

File: `protos/IcaroRobot.proto`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `bodyRadius` | `0.1085` | SPEC §4: Ø 21.7 cm. | Misure del robot |
| `bodyHeight` | `0.15` | SPEC §4. | Misure del robot |
| `groundClearance` | `0.008` | Body bottom above the floor. | Misure del robot |
| `mass` | `1.45` | SPEC §4: total, wheels included. | Misure del robot |
| `centerOfMassHeight` | `0.035` | SPEC §4: low centre of mass. | Palla |
| `centerOfMassX` | `0` | m forward of the centre (robots from Fusion, docs/FUSION.md). | Palla |
| `centerOfMassY` | `0` | m left of the centre. | Palla |
| `bodyInertia` | `[]` | kg m^2 about the centre of mass: ixx iyy izz ixy ixz iyz (SPEC §4.1); empty: a full cylinder. | Misure del robot |
| `wheelAngles` | `[45 135 225 315]` | SPEC §4.1: degrees CCW from forward, 3 or more. | Misure del robot |
| `wheelRadius` | `0.025` | SPEC §4.1. | Misure del robot |
| `wheelDistance` | `0.085` | SPEC §4.1: centre to the wheel mid plane. | Misure del robot |
| `wheelWidth` | `0.02` |  | Misure del robot |
| `wheelMass` | `0.035` |  | Misure del robot |
| `motorStallTorque` | `0.196` | SPEC §4.1: N m at the wheel, nominal voltage. | Trazione |
| `motorNoLoadSpeed` | `76.4` | SPEC §4.1: rad/s at the wheel (730 rpm). | Trazione |
| `motorNominalVoltage` | `12` | SPEC §4.1. | Trazione |
| `motorMaxTorque` | `0.4` | SPEC §4.1: driver current limit, N m. | Trazione |
| `motorFrictionTorque` | `0` | SPEC §4.1: gearbox Coulomb friction, N m. | Trazione |
| `motorRotorInertia` | `5e-5` | Rotor inertia seen at the wheel (x ratio^2), kg m^2. | Trazione |
| `motorStallCurrent` | `4.9` | SPEC §4.1: A at stall, nominal voltage (current and battery sag). | Trazione |
| `motorGains` | `[]` | Measured strength of each wheel motor, 1 = datasheet; empty: all 1. | Trazione |
| `motorTolerance` | `0` | Relative standard deviation between motors, drawn from noiseSeed. | Trazione |
| `encoderCountsPerTurn` | `460` | SPEC §4.1: counts per wheel turn. | Trazione |
| `batteryVoltage` | `12` | SPEC §4.2: at the start of the match. | Batteria |
| `batteryDropPerMinute` | `0` | SPEC §4.2: linear discharge, V per minute. | Batteria |
| `batteryResistance` | `0` | SPEC §4.2: ohm, cells + wires + connectors: the voltage sags under load. | Batteria |
| `batteryCapacity` | `0` | SPEC §4.2: Ah, 0 = never runs down. | Batteria |
| `batteryEmptyVoltage` | `0` | SPEC §4.2: V with the capacity used up, 0 = as at the start. | Batteria |
| `electronicsCurrent` | `0` | A always drawn by boards, sensors and camera. | Misure del robot |
| `irSensorAngles` | `[0 22.5 45 67.5 90 112.5 135 157.5 180 202.5 225 247.5 270 292.5 315 337.5]` | degrees CCW from forward. | Anello IR |
| `irRingRadius` | `0.09` | SPEC §4.2. | Anello IR |
| `irRingHeight` | `0.03` | Above the floor. | Anello IR |
| `irResponseAngles` | `[0 10 20 30 40 50 60 70 80 90]` | TSSP angular response: angle (deg)... | Anello IR |
| `irResponseGains` | `[1 0.98 0.95 0.88 0.78 0.65 0.5 0.35 0.18 0]` | ...and relative gain. | Anello IR |
| `irRange` | `3.0` | m: full-power pulses seen straight ahead up to here. | Anello IR |
| `irSoftness` | `1.0` | Width of each step, octaves of intensity. | Anello IR |
| `irNoise` | `5` | us, standard deviation. | Anello IR |
| `lineSensorAngles` | `[0 22.5 45 67.5 90 112.5 135 157.5 180 202.5 225 247.5 270 292.5 315 337.5]` |  | Sensori di linea |
| `lineSensorRadius` | `0.065` |  | Sensori di linea |
| `lineSensorHeight` | `0.005` | Above the floor. | Sensori di linea |
| `lineSensorRange` | `0.03` | Reading = 1023 * (1 - d_ir / range), see SPEC §4.2. | Sensori di linea |
| `lineSensorNoise` | `0.02` | Relative standard deviation. | Sensori di linea |
| `imuHeadingNoise` | `0.2` | deg, standard deviation. | IMU |
| `imuDrift` | `0.5` | deg per minute. | IMU |
| `gyroNoise` | `0.5` | deg/s, standard deviation. | IMU |
| `ultrasonicAngles` | `[0 90 180 270]` | degrees CCW from forward. | Ultrasuoni |
| `ultrasonicHeight` | `0.1` |  | Ultrasuoni |
| `ultrasonicAperture` | `0.52` | rad, cone of the 5 rays. | Ultrasuoni |
| `ultrasonicMaxRange` | `4` | m. | Ultrasuoni |
| `ultrasonicNoise` | `0.01` | Relative standard deviation. | Ultrasuoni |
| `mouthDepth` | `0.014` | Rules: the ball may enter the hull by 0.015 m at most. | Misure del robot |
| `mouthHeight` | `0.05` | Top of the mouth above the floor. | Misure del robot |
| `kickerForce` | `110` | SPEC §4.3: N on the plate at full power (tune on ball speed). | Kicker |
| `kickerStroke` | `0.035` | m, effective: see SPEC §4.3 (4 ms steps). | Kicker |
| `kickerMass` | `0.12` | kg, plate and plunger (heavy enough not to cross the ball in one step). | Kicker |
| `kickerPulse` | `0.02` | s of push per kick. | Kicker |
| `kickerReturnForce` | `2` | N, return spring. | Kicker |
| `kickerRecharge` | `2` | s, capacitor recharge. | Kicker |
| `dribblerRadius` | `0.007` | SPEC §4.3: roller of 12-15 mm. | Dribbler |
| `dribblerMass` | `0.01` |  | Dribbler |
| `dribblerStallTorque` | `0.02` | N m at nominal voltage. | Dribbler |
| `dribblerNoLoadSpeed` | `150` | rad/s at nominal voltage. | Dribbler |
| `dribblerMaxTorque` | `0.04` | N m, driver limit. | Dribbler |
| `dribblerRotorInertia` | `5e-6` | kg m^2 seen at the roller. | Dribbler |
| `dribblerStallCurrent` | `0` | A at stall, nominal voltage; 0 = its current is not counted. | Dribbler |
| `dribblerSqueeze` | `0.0015` | m the roller presses into a ball against the plate. | Dribbler |
| `omniLensFov` | `70.8` | Lens: degrees across the full sensor width (2.8 mm M12 lens on the OV7725). | Camera omnidirezionale |
| `omniLensProjection` | `"rettilineo"` | Lens projection. | Camera omnidirezionale |
| `omniLensK1` | `-0.05` | Radial distortion k1 (barrel < 0). | Camera omnidirezionale |
| `omniLensK2` | `0` | Radial distortion k2. | Camera omnidirezionale |
| `omniLensFocus` | `60` | mm, distance the lens is focused at. | Camera omnidirezionale |
| `omniLensAperture` | `2.0` | f-number: smaller = shallower focus. | Camera omnidirezionale |
| `omniLensVignetting` | `0.3` | 0 none .. 1 full cos^4 darkening of the corners. | Camera omnidirezionale |
| `omniCameraHeight` | `0` | mm, lens above the top plate. | Camera omnidirezionale |
| `omniCameraOffsetX` | `0` | mm, lens forward of the robot centre. | Camera omnidirezionale |
| `omniCameraOffsetY` | `0` | mm, lens left of the robot centre. | Camera omnidirezionale |
| `omniCameraTilt` | `0` | degrees, the camera leans forward. | Camera omnidirezionale |
| `omniCameraRotation` | `0` | degrees about the vertical: 0 = robot front at the top of the image. | Camera omnidirezionale |
| `omniMirrorShape` | `"iperbole"` | Mirror shape. | Camera omnidirezionale |
| `omniMirrorDiameter` | `60` | mm. | Camera omnidirezionale |
| `omniMirrorDistance` | `52` | mm, lens to mirror tip (hyperbola: a + sqrt(a^2 + b^2) is ideal). | Camera omnidirezionale |
| `omniMirrorConeAngle` | `60` | Cone: degrees between surface and axis. | Camera omnidirezionale |
| `omniMirrorA` | `20` | Hyperbola: a, mm. | Camera omnidirezionale |
| `omniMirrorB` | `25` | Hyperbola: b, mm. | Camera omnidirezionale |
| `omniMirrorRadius` | `60` | Sphere: radius, mm. | Camera omnidirezionale |
| `omniMirrorFocal` | `15` | Parabola: focal length, mm. | Camera omnidirezionale |
| `omniMirrorProfile` | `[0 0, 10 1.54, 20 5.61, 30 11.24]` | Measured profile: pairs r z in mm from the tip. | Camera omnidirezionale |
| `omniMirrorOffsetX` | `0` | mm, mirror axis forward of the lens axis. | Camera omnidirezionale |
| `omniMirrorOffsetY` | `0` | mm, mirror axis left of the lens axis. | Camera omnidirezionale |
| `omniMirrorTilt` | `0` | degrees, the mirror leans forward. | Camera omnidirezionale |
| `omniMirrorColor` | `0.8 0.81 0.82` | Reflectance of each colour (aluminium about 0.8, chrome 0.6, silvered glass 0.95). | Camera omnidirezionale |
| `omniMirrorFinish` | `"tornito"` | Surface finish. | Camera omnidirezionale |
| `omniMirrorRoughness` | `0.15` | degrees, rms tilt of the surface (blur). | Camera omnidirezionale |
| `omniMirrorRipplePeriod` | `0.1` | mm, turning feed or printed layer height. | Camera omnidirezionale |
| `omniMirrorRippleDepth` | `0` | um, height of those ridges. | Camera omnidirezionale |
| `omniMirrorDirt` | `0.1` | 0 clean .. 1 very dirty (dust, fingerprints). | Camera omnidirezionale |
| `omniMirrorScratches` | `0` | 0 none .. 1 many. | Camera omnidirezionale |
| `omniSupport` | `"tubo"` | What holds the mirror. | Camera omnidirezionale |
| `omniSupportDiameter` | `70` | mm, outside, at the bottom. | Camera omnidirezionale |
| `omniSupportTopDiameter` | `70` | mm, outside, at the top (cone). | Camera omnidirezionale |
| `omniSupportThickness` | `2` | mm, wall. | Camera omnidirezionale |
| `omniSupportIndex` | `1.49` | Refractive index (PMMA 1.49, polycarbonate 1.58, PETG 1.57). | Camera omnidirezionale |
| `omniSupportColor` | `0.985 0.99 0.99` | Light through one wall, per colour. | Camera omnidirezionale |
| `omniSupportDirt` | `0.1` | 0 clean .. 1 very dirty. | Camera omnidirezionale |
| `omniSupportPillars` | `3` | Pillars, for omniSupport "colonnine". | Camera omnidirezionale |
| `omniSupportPillarWidth` | `4` | mm. | Camera omnidirezionale |
| `omniMass` | `0.07` | kg: camera, mirror and support (part of mass). | Camera omnidirezionale |
| `omniUartBuffer` | `64` | bytes, receive buffer of that port. | Camera omnidirezionale |

## Palla IR (`IRBall { ... }`)

File: `protos/IRBall.proto`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `centerOfMassOffset` | `0` | SPEC §3: 0.000386 m measured, default 0. | Palla |

## Campo (`RCJInfraredField { ... }`)

File: `protos/RCJInfraredField.proto`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `wedgeRise` | `0.02` | SPEC §2: wedge rise at the wall, 0.01 to 0.03 m. | Urti e campo |

## Sala: luci e pubblico (`RCJHall { ... }`)

File: `protos/RCJHall.proto`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `flicker` | `0` | Ripple of the light, 0 steady .. 1 (LED drivers and fluorescent tubes 0.05-0.3). | Camera omnidirezionale |

## Texture del campo (poi `python3 scripts/gen_field_texture.py`)

File: `scripts/gen_field_texture.py`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `CARPET` | `(34, 120, 52)` | SPEC §2: carpet colour | Sensori di linea |

## Arbitro (`controllerArgs` dell'arbitro o `rcj_rules.DEFAULTS`)

File: `controllers/referee/rcj_rules.py`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `half_length` | `600.0` | s | Simulazione e arbitro |
| `lop_time` | `10.0` | s without progress before lack of progress | Simulazione e arbitro |
| `flip_angle` | `45.0` | deg of tilt beyond which a robot is turned over | Misure del robot |
| `flip_time` | `1.0` | s turned over before it is damaged | Misure del robot |
| `still_time` | `20.0` | s without moving (not stuck to a robot) before it is damaged | Misure del robot |
| `still_distance` | `0.02` | m: moving less is not moving | Misure del robot |
| `still_turn` | `10.0` | deg: turning less is not moving | Misure del robot |
| `repeat_count` | `3` | out of bounds (or multiple defenses) in repeat_window: damaged | Misure del robot |
| `repeat_window` | `60.0` | s of repeat_count | Misure del robot |
| `repair_time` | `60.0` | s a damaged robot needs before it may come back at a kick-off | Misure del robot |
| `early_start_distance` | `0.05` | m a robot may move before the start signal of a kick-off | Misure del robot |
| `early_start_turn` | `30.0` | deg a robot may turn before the start signal of a kick-off | Misure del robot |
| `unstick_time` | `5.0` | s two robots stay stuck together before the referee parts them | Misure del robot |
| `unstick_ball` | `0.30` | m: robots stuck with the ball this close are not parted | Misure del robot |
| `unstick_gap` | `0.02` | m left between two robots parted | Misure del robot |
| `team_damaged_goal` | `30.0` | s for each goal while a whole team is damaged at a kick-off | Misure del robot |
| `goal_tolerance` | `0.02` | m: the ball centre this close to its touching point on the back is a goal | Misure del robot |
| `ball_out_margin` | `0.03` | m beyond the walls before the ball is out of the field | Palla |
| `pushed_out_nudge` | `0.12` | m a robot pushed out by an opponent is moved back into the field | Misure del robot |
| `flip_contact_time` | `1.0` | s: touching an opponent this long before turning over = turned over by it | Misure del robot |
| `pushing_again` | `1.0` | s apart before the same two robots, without the ball, push again | Misure del robot |

## Modelli OpenMV: sensore e tempi del processore (`libraries/openmv_sim/models.py`)

File: `libraries/openmv_sim/models.py`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `full_well` | `12000` | OV7725: electrons at saturation, gain 1 | Camera omnidirezionale |
| `read_noise` | `12` | OV7725: electrons rms | Camera omnidirezionale |
| `full_well` | `4500` | OV5640: electrons at saturation, gain 1 | Camera omnidirezionale |
| `read_noise` | `3` | OV5640: electrons rms | Camera omnidirezionale |
| `find_blobs` | `0.03` | per pixel and threshold | Camera omnidirezionale |
| `blobs` | `10` | per blob found | Camera omnidirezionale |
| `binary` | `0.015` | per pixel and threshold | Camera omnidirezionale |
| `statistics` | `0.02` | per pixel (statistics, histograms) | Camera omnidirezionale |
| `regression` | `0.03` | per pixel | Camera omnidirezionale |
| `remap` | `0.05` | per pixel (linpolar, logpolar, lens_corr) | Camera omnidirezionale |
| `copy` | `0.005` | per pixel (copy, crop, conversions) | Camera omnidirezionale |
| `mask` | `0.01` | per pixel | Camera omnidirezionale |
| `filter` | `0.004` | per pixel and kernel tap | Camera omnidirezionale |
| `draw` | `0.02` | per pixel drawn | Camera omnidirezionale |
| `pixel` | `3` | per get_pixel/set_pixel call (MicroPython call overhead) | Camera omnidirezionale |
| `snapshot` | `300` | per snapshot, frame buffer handling | Camera omnidirezionale |
| `line` | `1.0` | per line of Python executed by the script | Camera omnidirezionale |
| `speed` | `1.0` | H7: processor time factor (H7 = 1) | Camera omnidirezionale |
| `reset_s` | `0.2` | H7: sensor.reset() time, s | Camera omnidirezionale |
| `speed` | `1.15` | H7 Plus: slower than H7 with frame buffers in SDRAM | Camera omnidirezionale |
| `reset_s` | `0.3` | H7 Plus: sensor.reset() time, s | Camera omnidirezionale |
| `speed` | `0.8` | RT1062: 600 MHz | Camera omnidirezionale |
| `reset_s` | `0.3` | RT1062: sensor.reset() time, s | Camera omnidirezionale |
| `speed` | `2.2` | M7: 216 MHz | Camera omnidirezionale |
| `reset_s` | `0.2` | M7: sensor.reset() time, s | Camera omnidirezionale |

## Teensy virtuale: tempo delle chiamate al core (`boards.h`, sketch con una scheda)

File: `libraries/arduino_sim/boards.h`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `imxrt1062::pinModeNs` | `100` | pinMode(). | Tempi del Teensy |
| `imxrt1062::digitalReadNs` | `20` | digitalRead() with a pin known only at run time. | Tempi del Teensy |
| `imxrt1062::digitalWriteNs` | `20` | digitalWrite() with a pin known only at run time. | Tempi del Teensy |
| `imxrt1062::fastPinNs` | `5` | digitalReadFast()/digitalWriteFast() with a constant pin. | Tempi del Teensy |
| `imxrt1062::analogReadNs` | `5000` | analogRead() at the default resolution and averaging. | Tempi del Teensy |
| `imxrt1062::analogWriteNs` | `500` | analogWrite(). | Tempi del Teensy |
| `imxrt1062::microsNs` | `30` | micros(). | Tempi del Teensy |
| `imxrt1062::millisNs` | `10` | millis(). | Tempi del Teensy |
| `imxrt1062::serialByteNs` | `50` | one byte printed on Serial (USB) or SerialN. | Tempi del Teensy |
| `imxrt1062::yieldNs` | `100` | yield(), also run after every loop(). | Tempi del Teensy |
| `imxrt1062::interruptNs` | `150` | entering and leaving an interrupt handler. | Tempi del Teensy |

## Teensy virtuale: segnali sui pin (`wired_robot.h`)

File: `libraries/arduino_sim/wired_robot.h`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `kSonarEchoDelayUs` | `450` | HC-SR04: end of the trigger pulse to the start of the echo. | Ultrasuoni |
| `kButtonPressS` | `0.2` | how long the "start" button is pressed at each start. | Simulazione e arbitro |

## Teensy virtuale: BNO055 sull'I2C (`bno055.h`)

File: `libraries/sim_models/bno055.h`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `bno055::magHorizontalUt` | `25.2` | uT, horizontal component of the Earth's field. | IMU |
| `bno055::magDownUt` | `39.3` | uT, vertical component (downwards). | IMU |
| `bno055::northDeg` | `90` | magnetic north on the field, degrees CCW from +X (90 = +Y). | IMU |
| `bno055::temperatureC` | `25` | degC, temperature of the chip (TEMP register). | IMU |

## Teensy virtuale: porta USB dei robot (`flash.py`)

File: `scripts/flash.py`

| Knob | Default | Note | Taratura |
|---|---|---|---|
| `USB_PORT_BASE` | `8650` | TCP port of the USB port of robot n: USB_PORT_BASE + n (giallo1 = 8651). | Simulazione e arbitro |

Totale: 190 knob.
