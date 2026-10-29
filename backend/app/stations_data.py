"""Approximate GPS coordinates of the stations in locals_data.py.

SAMPLE data for the prototype: each point is the rough centre of the station
(good to a few hundred metres). They are copied into the `stations` table the
first time the GPS check runs, so you can edit a coordinate in the database later.
"""

STATION_COORDS = {
    # Central
    "CSMT": (18.9400, 72.8353), "Masjid": (18.9519, 72.8365),
    "Sandhurst Road": (18.9609, 72.8399), "Byculla": (18.9764, 72.8327),
    "Chinchpokli": (18.9856, 72.8338), "Currey Road": (18.9948, 72.8332),
    "Parel": (19.0094, 72.8402), "Dadar": (19.0186, 72.8429),
    "Matunga": (19.0270, 72.8567), "Sion": (19.0390, 72.8619),
    "Kurla": (19.0654, 72.8794), "Vidyavihar": (19.0793, 72.8974),
    "Ghatkopar": (19.0860, 72.9086), "Vikhroli": (19.1111, 72.9275),
    "Kanjurmarg": (19.1303, 72.9319), "Bhandup": (19.1437, 72.9380),
    "Nahur": (19.1550, 72.9460), "Mulund": (19.1726, 72.9566),
    "Thane": (19.1860, 72.9758), "Kalva": (19.1960, 72.9990),
    "Mumbra": (19.1830, 73.0230), "Diva": (19.1890, 73.0430),
    "Kopar": (19.2100, 73.0630), "Dombivli": (19.2183, 73.0869),
    "Thakurli": (19.2230, 73.0990), "Kalyan": (19.2350, 73.1300),
    # Western
    "Churchgate": (18.9322, 72.8264), "Marine Lines": (18.9437, 72.8233),
    "Charni Road": (18.9520, 72.8191), "Grant Road": (18.9645, 72.8153),
    "Mumbai Central": (18.9696, 72.8193), "Mahalaxmi": (18.9826, 72.8236),
    "Lower Parel": (18.9980, 72.8300), "Prabhadevi": (19.0071, 72.8403),
    "Matunga Road": (19.0278, 72.8470), "Mahim Junction": (19.0410, 72.8407),
    "Bandra": (19.0544, 72.8402), "Khar Road": (19.0707, 72.8394),
    "Santacruz": (19.0819, 72.8416), "Vile Parle": (19.0996, 72.8438),
    "Andheri": (19.1197, 72.8464), "Jogeshwari": (19.1360, 72.8490),
    "Ram Mandir": (19.1510, 72.8500), "Goregaon": (19.1646, 72.8493),
    "Malad": (19.1864, 72.8484), "Kandivali": (19.2043, 72.8523),
    "Borivali": (19.2288, 72.8574), "Dahisar": (19.2502, 72.8590),
    "Mira Road": (19.2815, 72.8561), "Bhayandar": (19.3101, 72.8517),
    "Naigaon": (19.3525, 72.8470), "Vasai Road": (19.3833, 72.8320),
    "Nalasopara": (19.4172, 72.8190), "Virar": (19.4559, 72.8119),
    # Harbour
    "Dockyard Road": (18.9690, 72.8445), "Reay Road": (18.9770, 72.8460),
    "Cotton Green": (18.9860, 72.8450), "Sewri": (18.9990, 72.8570),
    "Vadala Road": (19.0170, 72.8590), "GTB Nagar": (19.0270, 72.8640),
    "Chunabhatti": (19.0510, 72.8730), "Tilak Nagar": (19.0670, 72.8880),
    "Chembur": (19.0620, 72.9000), "Govandi": (19.0550, 72.9150),
    "Mankhurd": (19.0510, 72.9320), "Vashi": (19.0630, 72.9990),
    "Sanpada": (19.0660, 73.0100), "Juinagar": (19.0540, 73.0170),
    "Nerul": (19.0330, 73.0190), "Seawoods-Darave": (19.0220, 73.0190),
    "CBD Belapur": (19.0230, 73.0390), "Kharghar": (19.0260, 73.0620),
    "Mansarovar": (19.0170, 73.0850), "Khandeshwar": (19.0100, 73.0990),
    "Panvel": (18.9930, 73.1100),
    # Trans-Harbour (extra stations)
    "Airoli": (19.1570, 72.9990), "Rabale": (19.1380, 73.0000),
    "Ghansoli": (19.1230, 73.0060), "Kopar Khairane": (19.1030, 73.0110),
    "Turbhe": (19.0720, 73.0130),
}
