"""
Descriptions and specifications for the demo products (keyed by their image name).
The brands are invented for the demo, so these are typical specs for each kind of product
at its price; edit them in the admin panel like any other product.
"""

DETAILS = {
    "smartphone": (
        "The Nova X Pro is a flagship phone built around a 6.7-inch 120Hz OLED display that stays sharp and "
        "bright outdoors. A triple 50 MP camera system with optical stabilisation handles low light, portraits "
        "and 4K video, while 256 GB of storage leaves room for years of photos.\n\n"
        "A 5,000 mAh battery lasts a full day of heavy use and tops up quickly with 67W wired charging. "
        "The aluminium frame and Gorilla Glass back are IP68 water and dust resistant.",
        """Display: 6.7" AMOLED, 2400 x 1080, 120Hz, 1300 nits peak
Processor: Octa-core 4nm flagship chipset
RAM / Storage: 12 GB / 256 GB
Rear cameras: 50 MP main (OIS) + 50 MP ultra-wide + 50 MP 3x telephoto
Front camera: 32 MP
Video: 4K at 60 fps
Battery: 5000 mAh, 67W wired, 15W wireless charging
Connectivity: 5G, Wi-Fi 6E, Bluetooth 5.3, NFC
Build: Aluminium frame, Gorilla Glass Victus 2, IP68
Weight: 205 g
In the box: Phone, USB-C cable, 67W charger, case
Warranty: 1 year manufacturer warranty""",
    ),
    "laptop": (
        "The AeroBook 14 is a thin-and-light laptop for work and study. Its 14-inch 2.8K display is crisp "
        "for documents and accurate for photo editing, and the aluminium unibody weighs just 1.2 kg.\n\n"
        "16 GB of RAM and a fast 1 TB SSD keep dozens of browser tabs and apps running smoothly, and the "
        "battery lasts a working day. A backlit keyboard, large glass trackpad and 1080p webcam round it off.",
        """Display: 14" 2.8K (2880 x 1800) IPS, 90Hz, 100% sRGB
Processor: 12-core latest-generation mobile processor
Graphics: Integrated
Memory: 16 GB LPDDR5
Storage: 1 TB NVMe SSD
Battery: 70 Wh, up to 12 hours, 65W USB-C fast charging
Ports: 2 x USB-C (Thunderbolt), 1 x USB-A, HDMI 2.1, 3.5 mm audio
Webcam: 1080p with privacy shutter
Keyboard: Backlit, fingerprint reader in power key
Weight: 1.2 kg
Operating system: Windows 11 Home
Warranty: 1 year""",
    ),
    "tv": (
        "Vision 55 brings 4K HDR pictures to a 55-inch screen with slim bezels. Dolby Vision and HDR10 bring "
        "out detail in bright and dark scenes, and the 4K upscaling engine sharpens older content.\n\n"
        "Every major streaming app is built in, voice search works from the remote, and Dolby Audio speakers "
        "fill a living room. Three HDMI ports, including one with eARC, connect a soundbar, console and set-top box.",
        """Screen size: 55" (139 cm)
Resolution: 4K Ultra HD (3840 x 2160)
Panel: LED, 60Hz with MEMC
HDR: Dolby Vision, HDR10, HLG
Sound: 24W, Dolby Audio, 2 speakers
Smart TV: Built-in streaming apps, voice remote, screen mirroring
Ports: 3 x HDMI (1 x eARC), 2 x USB, optical out, LAN
Connectivity: Dual-band Wi-Fi, Bluetooth 5.0
Wall mount: VESA 200 x 200 (bracket in the box)
Dimensions without stand: 123 x 71 x 8 cm
Warranty: 1 year, plus 1 year on the panel""",
    ),
    "headphones": (
        "Pulse ANC are over-ear wireless headphones with adaptive noise cancelling that adjusts to trains, "
        "offices and flights. Large 40 mm drivers give rich bass and clear vocals.\n\n"
        "Battery life reaches 40 hours with noise cancelling on, and 10 minutes of charging gives 5 hours of "
        "listening. Memory-foam cushions stay comfortable for long sessions, and the headphones fold flat into "
        "the hard case.",
        """Type: Over-ear, wireless
Drivers: 40 mm dynamic
Noise cancelling: Adaptive ANC with transparency mode
Battery: Up to 40 hours (ANC on), 60 hours (ANC off)
Fast charge: 10 minutes for 5 hours
Bluetooth: 5.3, multipoint (2 devices)
Codecs: SBC, AAC, LDAC
Microphones: 6, with call noise reduction
Controls: Touch and voice assistant
Weight: 250 g
In the box: Headphones, hard case, USB-C cable, 3.5 mm audio cable
Warranty: 1 year""",
    ),
    "smartwatch": (
        "Orbit is a smartwatch with a bright always-on AMOLED display and a lightweight aluminium case. "
        "It tracks heart rate, blood oxygen, sleep and stress around the clock, and over 100 workout modes.\n\n"
        "Built-in GPS maps runs and rides without your phone, notifications and calls come straight to your "
        "wrist, and the battery lasts up to 7 days.",
        """Display: 1.43" AMOLED, 466 x 466, always-on
Case: Aluminium, 46 mm
Sensors: Heart rate, SpO2, accelerometer, gyroscope, barometer
Health: 24/7 heart rate, SpO2, sleep and stress tracking
Sports: 100+ workout modes, built-in dual-band GPS
Water resistance: 5 ATM
Battery: Up to 7 days typical, 2 hours full charge
Connectivity: Bluetooth 5.2, Bluetooth calling
Compatibility: Android 8+ and iOS 14+
Weight: 38 g without strap
Warranty: 1 year""",
    ),
    "camera": (
        "The SnapShot M50 is a compact mirrorless camera that is easy to learn and grows with you. "
        "The 24 MP APS-C sensor takes clean, detailed photos, and fast eye-tracking autofocus keeps people "
        "and pets sharp.\n\n"
        "It records 4K video, has a flip-out touchscreen for vlogging, and comes with a 15–45 mm kit lens "
        "that covers wide landscapes to portraits.",
        """Sensor: 24.2 MP APS-C CMOS
Lens: 15-45 mm f/3.5-6.3 kit lens with stabilisation
Autofocus: Dual Pixel AF with eye detection
ISO: 100-25600
Burst: 10 fps
Video: 4K at 24 fps, Full HD at 120 fps
Screen: 3" vari-angle touchscreen
Viewfinder: 2.36M-dot OLED electronic viewfinder
Connectivity: Wi-Fi, Bluetooth, micro-HDMI, USB-C
Battery: Approx. 300 shots per charge
Weight: 390 g with battery and card
Warranty: 2 years""",
    ),
    "washing-machine": (
        "The FreshCare 8 kg front-load washing machine cleans thoroughly while using less water and power. "
        "Its inverter motor is quiet and long-lasting, and 14 wash programmes cover everything from cottons "
        "to delicate wool.\n\n"
        "Steam hygiene removes allergens, quick wash finishes small loads in 15 minutes, and the delay timer "
        "lets you run it at a convenient time.",
        """Capacity: 8 kg
Type: Front load, fully automatic
Motor: Inverter, low noise
Spin speed: Up to 1400 RPM
Programmes: 14, including steam hygiene, quick wash, wool and baby care
Energy rating: 5 star
Features: Delay start, child lock, auto restart, in-built heater
Drum: Stainless steel
Dimensions (W x D x H): 60 x 57 x 85 cm
Warranty: 2 years on product, 10 years on motor""",
    ),
    "refrigerator": (
        "The ChillMax 340 L is a frost-free double-door refrigerator with a digital inverter compressor that "
        "saves power and runs quietly.\n\n"
        "The convertible freezer switches to extra fridge space when you need it, multi-airflow cooling keeps "
        "food fresh on every shelf, and toughened glass shelves hold heavy pots. It works through power cuts "
        "with home inverter support.",
        """Capacity: 340 litres (fridge 250 L, freezer 90 L)
Type: Frost-free, double door
Compressor: Digital inverter
Energy rating: 3 star
Convertible: Freezer can switch to fridge mode
Shelves: Toughened glass, spill-proof
Features: Multi-airflow cooling, deodoriser, LED lighting, stabiliser-free operation
Dimensions (W x D x H): 60 x 67 x 172 cm
Warranty: 1 year on product, 10 years on compressor""",
    ),
    "e-scooter": (
        "Urban Glide is a foldable electric kick scooter for short city trips. A 350W motor reaches 25 km/h "
        "and the battery covers about 35 km on a charge.\n\n"
        "Front and rear braking, a bright headlight and puncture-resistant tyres keep rides safe, and it folds "
        "in three seconds to carry onto a bus or under a desk.",
        """Motor: 350W brushless hub motor
Top speed: 25 km/h
Range: Up to 35 km per charge
Battery: 36V, 10.4 Ah lithium-ion
Charging time: 5-6 hours
Brakes: Front electronic brake, rear disc brake
Tyres: 10" pneumatic, puncture resistant
Max load: 100 kg
Lights: LED headlight and brake light
Folded size: 108 x 44 x 49 cm
Weight: 14 kg
Warranty: 1 year (6 months on battery)""",
    ),
    "sofa": (
        "The Lounge three-seater sofa pairs a solid wood frame with high-density foam cushions that keep "
        "their shape for years.\n\n"
        "The stain-resistant fabric wipes clean easily, the deep seats are made for long evenings, and the "
        "clean, modern lines suit most living rooms. Delivered with free assembly.",
        """Seating: 3 seater
Frame: Solid sheesham wood
Cushions: High-density foam (32 density) with fibre top layer
Upholstery: Stain-resistant polyester fabric
Colour: Terracotta orange
Dimensions (W x D x H): 198 x 86 x 84 cm
Seat height: 44 cm
Weight capacity: 300 kg
Assembly: Free installation
Warranty: 3 years on frame""",
    ),
    "recliner": (
        "The Comfort push-back recliner leans back smoothly when you push against the backrest, with a "
        "footrest that lifts as you recline.\n\n"
        "Plush padding and soft-touch upholstery make it a great reading or TV chair, and its compact size "
        "fits bedrooms and smaller living rooms.",
        """Type: Single seater, push-back recliner
Recline: Up to 150 degrees with footrest
Frame: Engineered wood and metal mechanism
Upholstery: Soft-touch fabric
Padding: High-resilience foam
Dimensions (W x D x H): 80 x 90 x 100 cm (reclined depth 150 cm)
Weight capacity: 120 kg
Assembly: Ready to use
Warranty: 1 year on mechanism""",
    ),
    "bicycle": (
        "The TrailRider is a 21-speed bicycle with a light alloy frame for daily commutes and weekend trails. "
        "Shimano gears shift smoothly on hills, and dual disc brakes stop confidently in the wet.\n\n"
        "A front suspension fork soaks up bumps, and the 27.5-inch wheels roll easily over rough roads.",
        """Frame: Alloy, 18" (for riders 5'5" to 6')
Gears: 21-speed Shimano
Brakes: Front and rear mechanical disc
Suspension: Front fork, 80 mm travel
Wheels: 27.5" double-wall alloy rims
Tyres: 27.5 x 2.1" all-terrain
Weight: 15 kg
Assembly: 85% pre-assembled
Warranty: Lifetime on frame, 1 year on parts""",
    ),
    "game-controller": (
        "The PlayBox Pro wireless controller gives low-latency control for console and PC games. "
        "Advanced haptics and adaptive triggers make every shot and step feel real.\n\n"
        "Textured grips, two remappable back buttons and a 30-hour battery are made for long sessions.",
        """Connection: 2.4 GHz wireless dongle, Bluetooth 5.1, USB-C wired
Compatibility: Console, Windows PC, Android
Latency: Under 4 ms (2.4 GHz)
Feedback: Advanced haptics, adaptive triggers
Extras: 2 remappable back buttons, 6-axis motion sensor
Battery: Up to 30 hours, USB-C charging
Weight: 260 g
In the box: Controller, wireless dongle, USB-C cable
Warranty: 1 year""",
    ),
}
