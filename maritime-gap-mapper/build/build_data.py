#!/usr/bin/env python3
"""
Build-time offline GIS pipeline for Maritime Gap & Blockade Mapper.
Reads Natural Earth 1:50m Admin-0 Countries and generates:
  1. Normalized country metadata & quantized map polygons (with mainland/overseas tiers)
  2. Adaptive 3-tier spherical Voronoi ocean graph on S^2 (zero polar/antimeridian seams)
  3. Permanent artificial canal exclusion (Suez, Panama, Kiel, Corinth)
  4. Explicit narrow natural strait portal registry (all 20+ required straits guaranteed navigable)
  5. Coastal sample clusters for sub-15ms spherical MRBM distance fields & geodesic ring rendering
  6. Compact land bitmask (0.125 deg) for instant geodesic line-tightening visibility checks
"""

import json
import math
import os
import struct
import time
import zlib
from collections import defaultdict, deque

import numpy as np
from scipy.spatial import ConvexHull, cKDTree
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree

EARTH_RADIUS_KM = 6371.0088
KM_PER_NM = 1.852
EARTH_RADIUS_NM = EARTH_RADIUS_KM / KM_PER_NM

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(BASE_DIR, "data_cache")
NE_PATH = os.path.join(CACHE_DIR, "ne_50m_admin_0_countries.geojson")
OUT_META_JSON = os.path.join(CACHE_DIR, "world_meta.json")
OUT_BIN_ZLIB = os.path.join(CACHE_DIR, "world_graph.bin.zlib")

# Sovereign mapping for overseas territories in Natural Earth 50m
SOV_TO_ISO = {
    "US1": "USA",
    "GB1": "GBR",
    "FR1": "FRA",
    "DN1": "DNK",
    "NL1": "NLD",
    "AU1": "AUS",
    "NZ1": "NZL",
    "CH1": "CHN",
    "FI1": "FIN",
    "IS1": "ISR",
    "KA1": "KAZ",
    "CU1": "CUB",
}

# Bounding boxes defining mainland + primary exclaves for multi-region countries
# Polygons outside these boxes are tagged tier=1 (overseas territories).
MAINLAND_BBOXES = {
    # Metropolitan France + Corsica (excludes French Guiana, Reunion, Martinique, Guadeloupe, Mayotte)
    "FRA": [(-6.0, 41.0, 10.5, 51.5)],
    # Norway mainland + Svalbard + Jan Mayen (excludes Antarctic Bouvet Island)
    "NOR": [(-10.0, 57.5, 34.0, 81.5)],
    # Netherlands mainland Europe (excludes Caribbean BES islands if inside NLD)
    "NLD": [(3.0, 50.5, 7.5, 53.8)],
    # United States: Lower 48 + Alaska + Hawaii (all 50 states; territories are separate features)
    "USA": [(-180.0, 18.0, -65.0, 72.0), (170.0, 50.0, 180.0, 72.0)],
    # Spain: Iberian mainland + Balearics + Ceuta/Melilla + Canaries
    "ESP": [(-19.0, 27.0, 5.0, 44.5)],
    # Portugal: Mainland (Azores & Madeira tagged overseas)
    "PRT": [(-10.0, 36.5, -6.0, 42.5)],
    # Australia: Mainland + Tasmania
    "AUS": [(112.0, -44.5, 155.0, -9.5)],
    # New Zealand: North + South + Stewart Islands
    "NZL": [(165.0, -48.0, 179.5, -34.0)],
    # Russia: all mainland + Kaliningrad + Sakhalin + Kurils + Arctic islands
    "RUS": [(18.5, 41.0, 180.0, 82.5), (-180.0, 60.0, -168.0, 72.0)],
}

# Explicit artificial canal land blockers (permanent impassable land)
ARTIFICIAL_CANAL_BLOCKERS = [
    # Suez Canal (blocks Red Sea <-> Mediterranean across Sinai Isthmus)
    Polygon([(32.0, 29.7), (32.8, 29.7), (32.8, 31.4), (32.0, 31.4)]),
    # Panama Canal (blocks Caribbean <-> Pacific across Isthmus of Panama)
    Polygon([(-80.2, 8.7), (-79.3, 8.7), (-79.3, 9.6), (-80.2, 9.6)]),
    # Kiel Canal (blocks North Sea <-> Baltic across Jutland base)
    Polygon([(8.8, 53.7), (10.3, 53.7), (10.3, 54.5), (8.8, 54.5)]),
    # Corinth Canal (blocks Gulf of Corinth <-> Saronic Gulf across Peloponnese isthmus)
    Polygon([(22.8, 37.8), (23.2, 37.8), (23.2, 38.05), (22.8, 38.05)]),
]

# High-interest maritime choke regions for Tier-3 ultra-fine ocean sampling (lon_min, lat_min, lon_max, lat_max)
CHOKE_REGIONS = [
    (-12.0, 30.0, 42.5, 72.0),    # Europe, Med, Black Sea, Baltic, North Sea, GIUK
    (32.0, 10.0, 68.0, 32.0),     # Red Sea, Bab el-Mandeb, Persian Gulf, Hormuz, Gulf of Oman
    (75.0, 4.0, 86.0, 14.0),      # India, Sri Lanka, Palk Strait, Gulf of Mannar
    (93.0, -12.0, 152.0, 56.0),   # Malacca, Indonesia, Philippines, SCS, ECS, Taiwan, Japan, Korea, Okhotsk
    (165.0, 50.0, 180.0, 70.0),   # Bering / Aleutians West
    (-180.0, 50.0, -155.0, 70.0), # Bering / Aleutians East
    (-86.0, 18.0, -50.0, 62.0),   # Florida, Cuba, US East, Gulf of St Lawrence, Cabot, Belle Isle, Maritimes
    (-138.0, 46.0, -122.0, 61.0), # BC / Vancouver Island / Haida Gwaii / SE Alaska
    (-130.0, 62.0, -55.0, 83.0),  # Canadian Arctic Archipelago, Northwest Passage, Hudson Strait, Davis Strait
    (-75.0, 58.0, -10.0, 82.0),   # Baffin, GIUK, Denmark Strait, Svalbard
    (-76.0, -57.0, -54.0, -48.0), # Strait of Magellan, Tierra del Fuego, Falkland Islands
    (170.0, -43.0, 178.0, -39.0), # Cook Strait
]

# Curated Natural Strait Registry:
# Guarantees navigability for narrow straits (<45 km) AND provides canonical names & true geodesic widths.
# Fields:
#   name, basinA (lon, lat), basinB (lon, lat),
#   anchorA (lon, lat, iso3), anchorB (lon, lat, iso3),
#   width_km, inject_portal (True for narrow straits that 36km mesh might pinch shut)
STRAIT_REGISTRY = [
    # Black Sea & Turkish Straits (share central Sea of Marmara node for guaranteed connectivity)
    {
        "name": "Bosporus",
        "basinA": (29.25, 41.45), "basinB": (28.05, 40.70),
        "anchorA": (29.07, 41.12, "TUR"), "anchorB": (29.09, 41.12, "TUR"),
        "width_km": 0.75, "inject_portal": True,
    },
    {
        "name": "Dardanelles",
        "basinA": (28.05, 40.70), "basinB": (25.85, 39.95),
        "anchorA": (26.38, 40.15, "TUR"), "anchorB": (26.40, 40.14, "TUR"),
        "width_km": 1.3, "inject_portal": True,
    },
    {
        "name": "Kerch Strait",
        "basinA": (37.20, 46.00), "basinB": (36.55, 44.75),
        "anchorA": (36.55, 45.35, "UKR"), "anchorB": (36.62, 45.34, "RUS"),
        "width_km": 4.5, "inject_portal": True,
    },
    # Danish Straits
    {
        "name": "Danish Straits (Øresund)",
        "basinA": (12.80, 55.15), "basinB": (12.25, 56.35),
        "anchorA": (12.61, 56.04, "DNK"), "anchorB": (12.68, 56.05, "SWE"),
        "width_km": 4.0, "inject_portal": True,
    },
    {
        "name": "Danish Straits (Great Belt)",
        "basinA": (11.15, 54.60), "basinB": (10.95, 56.10),
        "anchorA": (10.80, 55.32, "DNK"), "anchorB": (11.10, 55.34, "DNK"),
        "width_km": 16.0, "inject_portal": True,
    },
    {
        "name": "Danish Straits (Little Belt)",
        "basinA": (10.10, 54.75), "basinB": (10.25, 55.85),
        "anchorA": (9.74, 55.52, "DNK"), "anchorB": (9.76, 55.51, "DNK"),
        "width_km": 0.9, "inject_portal": True,
    },
    # Western Med & Europe
    {
        "name": "Strait of Gibraltar",
        "basinA": (-5.00, 36.05), "basinB": (-6.25, 35.95),
        "anchorA": (-5.61, 36.01, "ESP"), "anchorB": (-5.58, 35.88, "MAR"),
        "width_km": 14.3, "inject_portal": True,
    },
    {
        "name": "Strait of Messina",
        "basinA": (15.55, 38.45), "basinB": (15.65, 37.75),
        "anchorA": (15.65, 38.25, "ITA"), "anchorB": (15.69, 38.24, "ITA"),
        "width_km": 3.1, "inject_portal": True,
    },
    {
        "name": "English Channel (Strait of Dover)",
        "basinA": (2.05, 51.35), "basinB": (0.85, 50.65),
        "anchorA": (1.35, 51.13, "GBR"), "anchorB": (1.68, 50.87, "FRA"),
        "width_km": 33.3, "inject_portal": True,
    },
    {
        "name": "Strait of Otranto",
        "basinA": (18.90, 40.90), "basinB": (19.00, 39.65),
        "anchorA": (18.50, 40.15, "ITA"), "anchorB": (19.35, 40.35, "ALB"),
        "width_km": 72.0, "inject_portal": False,
    },
    # Middle East
    {
        "name": "Strait of Hormuz",
        "basinA": (55.55, 26.25), "basinB": (57.10, 26.20),
        "anchorA": (56.37, 26.22, "OMN"), "anchorB": (56.45, 26.57, "IRN"),
        "width_km": 39.0, "inject_portal": True,
    },
    {
        "name": "Bab el-Mandeb",
        "basinA": (43.05, 13.15), "basinB": (43.85, 12.25),
        "anchorA": (43.45, 12.68, "YEM"), "anchorB": (43.30, 12.48, "DJI"),
        "width_km": 26.0, "inject_portal": True,
    },
    # Southeast Asia & Indonesia
    {
        "name": "Malacca & Singapore Strait",
        "basinA": (102.60, 1.85), "basinB": (104.70, 1.45),
        "anchorA": (103.85, 1.25, "SGP"), "anchorB": (103.90, 1.12, "IDN"),
        "width_km": 15.0, "inject_portal": True,
    },
    {
        "name": "Sunda Strait",
        "basinA": (106.15, -5.65), "basinB": (104.90, -6.65),
        "anchorA": (105.87, -6.02, "IDN"), "anchorB": (105.68, -5.88, "IDN"),
        "width_km": 24.0, "inject_portal": True,
    },
    {
        "name": "Lombok Strait",
        "basinA": (115.75, -7.90), "basinB": (115.60, -9.15),
        "anchorA": (115.62, -8.45, "IDN"), "anchorB": (115.83, -8.50, "IDN"),
        "width_km": 20.0, "inject_portal": True,
    },
    {
        "name": "Makassar Strait",
        "basinA": (118.90, 0.80), "basinB": (118.20, -3.50),
        "anchorA": (117.60, -1.00, "IDN"), "anchorB": (119.30, -1.00, "IDN"),
        "width_km": 120.0, "inject_portal": False,
    },
    # East & Northeast Asia
    {
        "name": "Qiongzhou Strait",
        "basinA": (109.40, 20.10), "basinB": (111.15, 20.15),
        "anchorA": (110.25, 20.25, "CHN"), "anchorB": (110.25, 20.05, "CHN"),
        "width_km": 20.0, "inject_portal": True,
    },
    {
        "name": "Taiwan Strait",
        "basinA": (119.80, 25.50), "basinB": (119.20, 23.20),
        "anchorA": (119.55, 25.45, "CHN"), "anchorB": (120.90, 24.80, "TWN"),
        "width_km": 130.0, "inject_portal": False,
    },
    {
        "name": "Luzon Strait",
        "basinA": (120.30, 20.30), "basinB": (123.20, 20.30),
        "anchorA": (120.85, 21.90, "TWN"), "anchorB": (121.30, 18.55, "PHL"),
        "width_km": 250.0, "inject_portal": False,
    },
    {
        "name": "Korea / Tsushima Strait",
        "basinA": (129.80, 35.60), "basinB": (128.40, 33.70),
        "anchorA": (129.05, 35.05, "KOR"), "anchorB": (129.95, 33.90, "JPN"),
        "width_km": 96.0, "inject_portal": False,
    },
    {
        "name": "Tsugaru Strait",
        "basinA": (139.65, 41.35), "basinB": (141.75, 41.55),
        "anchorA": (140.25, 41.42, "JPN"), "anchorB": (140.42, 41.25, "JPN"),
        "width_km": 19.5, "inject_portal": True,
    },
    {
        "name": "La Pérouse (Soya) Strait",
        "basinA": (141.35, 45.75), "basinB": (143.15, 45.70),
        "anchorA": (142.08, 45.90, "RUS"), "anchorB": (141.94, 45.52, "JPN"),
        "width_km": 42.0, "inject_portal": True,
    },
    {
        "name": "Strait of Tartary",
        "basinA": (141.05, 51.15), "basinB": (141.60, 53.75),
        "anchorA": (141.38, 52.17, "RUS"), "anchorB": (141.50, 52.17, "RUS"),
        "width_km": 7.3, "inject_portal": True,
    },
    # North Pacific & Arctic & North Atlantic
    {
        "name": "Bering Strait",
        "basinA": (-168.80, 64.95), "basinB": (-168.80, 66.55),
        "anchorA": (-169.65, 66.08, "RUS"), "anchorB": (-168.08, 65.63, "USA"),
        "width_km": 82.5, "inject_portal": True,
    },
    {
        "name": "Denmark Strait",
        "basinA": (-27.00, 67.50), "basinB": (-29.50, 64.50),
        "anchorA": (-31.90, 66.40, "GRL"), "anchorB": (-24.50, 65.50, "ISL"),
        "width_km": 290.0, "inject_portal": False,
    },
    {
        "name": "Strait of Belle Isle",
        "basinA": (-57.15, 51.15), "basinB": (-55.35, 52.10),
        "anchorA": (-56.75, 51.45, "CAN"), "anchorB": (-56.55, 51.35, "CAN"),
        "width_km": 15.0, "inject_portal": True,
    },
    {
        "name": "Cabot Strait",
        "basinA": (-60.30, 47.45), "basinB": (-59.10, 46.60),
        "anchorA": (-60.35, 47.02, "CAN"), "anchorB": (-59.30, 47.62, "CAN"),
        "width_km": 104.0, "inject_portal": False,
    },
    {
        "name": "Nares Strait",
        "basinA": (-70.50, 78.20), "basinB": (-61.00, 82.40),
        "anchorA": (-68.50, 80.50, "CAN"), "anchorB": (-66.20, 80.40, "GRL"),
        "width_km": 26.0, "inject_portal": True,
    },
    {
        "name": "Lancaster Sound",
        "basinA": (-79.00, 74.10), "basinB": (-88.00, 74.20),
        "anchorA": (-82.50, 74.55, "CAN"), "anchorB": (-82.50, 73.75, "CAN"),
        "width_km": 80.0, "inject_portal": True,
    },
    {
        "name": "Cook Strait",
        "basinA": (173.95, -40.75), "basinB": (175.05, -41.75),
        "anchorA": (174.60, -41.20, "NZL"), "anchorB": (174.30, -41.25, "NZL"),
        "width_km": 22.0, "inject_portal": True,
    },
    {
        "name": "Strait of Magellan",
        "basinA": (-74.80, -52.60), "basinB": (-68.10, -52.45),
        "anchorA": (-69.60, -52.50, "CHL"), "anchorB": (-69.55, -52.53, "CHL"),
        "width_km": 3.5, "inject_portal": True,
    },
    # Indian Subcontinent (Palk Strait — Bay of Bengal <-> Gulf of Mannar)
    {
        "name": "Palk Strait",
        "basinA": (80.60, 10.15), "basinB": (78.85, 8.45),
        "anchorA": (79.35, 9.28, "IND"), "anchorB": (79.90, 9.05, "LKA"),
        "width_km": 30.0, "inject_portal": True,
    },
    # Philippines Archipelago
    {
        "name": "San Bernardino Strait",
        "basinA": (123.60, 12.60), "basinB": (124.75, 12.75),
        "anchorA": (124.12, 12.56, "PHL"), "anchorB": (124.22, 12.48, "PHL"),
        "width_km": 15.0, "inject_portal": True,
    },
    {
        "name": "Surigao Strait",
        "basinA": (124.90, 9.85), "basinB": (126.15, 10.25),
        "anchorA": (125.25, 10.05, "PHL"), "anchorB": (125.45, 9.88, "PHL"),
        "width_km": 22.0, "inject_portal": True,
    },
    {
        "name": "Basilan Strait",
        "basinA": (121.65, 6.85), "basinB": (122.45, 6.70),
        "anchorA": (122.08, 6.90, "PHL"), "anchorB": (122.05, 6.72, "PHL"),
        "width_km": 16.0, "inject_portal": True,
    },
    {
        "name": "Balabac Strait",
        "basinA": (116.50, 7.65), "basinB": (117.75, 7.65),
        "anchorA": (117.05, 7.85, "PHL"), "anchorB": (117.05, 7.05, "MYS"),
        "width_km": 50.0, "inject_portal": True,
    },
    # Aleutian Islands Passes
    {
        "name": "Unimak Pass",
        "basinA": (-165.45, 54.65), "basinB": (-164.85, 53.95),
        "anchorA": (-165.15, 54.40, "USA"), "anchorB": (-165.40, 54.25, "USA"),
        "width_km": 18.5, "inject_portal": True,
    },
    # Canadian Maritimes & BC Inside Passage
    {
        "name": "Northumberland Strait",
        "basinA": (-64.55, 46.85), "basinB": (-62.10, 45.85),
        "anchorA": (-63.78, 46.22, "CAN"), "anchorB": (-63.75, 46.12, "CAN"),
        "width_km": 13.0, "inject_portal": True,
    },
    {
        "name": "Strait of Canso",
        "basinA": (-61.55, 45.78), "basinB": (-61.15, 45.45),
        "anchorA": (-61.39, 45.63, "CAN"), "anchorB": (-61.37, 45.64, "CAN"),
        "width_km": 1.5, "inject_portal": True,
    },
    {
        "name": "Strait of Juan de Fuca",
        "basinA": (-124.85, 48.45), "basinB": (-123.35, 48.95),
        "anchorA": (-124.30, 48.55, "CAN"), "anchorB": (-124.35, 48.35, "USA"),
        "width_km": 19.0, "inject_portal": True,
    },
    {
        "name": "Johnstone Strait",
        "basinA": (-124.85, 49.85), "basinB": (-127.80, 51.05),
        "anchorA": (-126.20, 50.48, "CAN"), "anchorB": (-126.18, 50.52, "CAN"),
        "width_km": 4.0, "inject_portal": True,
    },
    # Canadian Arctic Archipelago (Northwest Passage)
    {
        "name": "Barrow Strait",
        "basinA": (-91.50, 74.35), "basinB": (-99.50, 74.30),
        "anchorA": (-95.00, 74.70, "CAN"), "anchorB": (-95.00, 74.10, "CAN"),
        "width_km": 55.0, "inject_portal": True,
    },
    {
        "name": "Prince of Wales Strait",
        "basinA": (-115.50, 73.60), "basinB": (-120.50, 71.20),
        "anchorA": (-118.20, 72.70, "CAN"), "anchorB": (-117.80, 72.60, "CAN"),
        "width_km": 16.0, "inject_portal": True,
    },
    {
        "name": "Dolphin & Union Strait",
        "basinA": (-117.80, 69.65), "basinB": (-112.50, 68.35),
        "anchorA": (-115.00, 69.05, "CAN"), "anchorB": (-115.10, 68.78, "CAN"),
        "width_km": 32.0, "inject_portal": True,
    },
    {
        "name": "Fury and Hecla Strait",
        "basinA": (-80.80, 69.55), "basinB": (-86.20, 70.10),
        "anchorA": (-83.50, 69.92, "CAN"), "anchorB": (-83.50, 69.88, "CAN"),
        "width_km": 2.0, "inject_portal": True,
    },
    # Timor / Indonesia
    {
        "name": "Ombai Strait",
        "basinA": (124.60, -8.75), "basinB": (126.10, -8.25),
        "anchorA": (125.10, -8.30, "IDN"), "anchorB": (125.25, -8.55, "TLS"),
        "width_km": 27.0, "inject_portal": True,
    },
]

# Additional named chokepoint landmarks for clean labeling of naturally-cut wide gaps
NAMED_GAP_LANDMARKS = [
    ("Iceland – UK (GIUK)", -9.0, 61.5, 420.0),
    ("UK – Norway (GIUK-N)", 2.0, 60.8, 250.0),
    ("Norway – Svalbard (Bear Island Gap)", 19.5, 74.0, 380.0),
    ("Svalbard – Greenland (Fram Strait)", -2.0, 79.0, 350.0),
    ("Davis Strait", -58.0, 66.5, 380.0),
    ("Skagerrak", 9.5, 57.9, 140.0),
    ("Kattegat", 11.4, 56.9, 130.0),
    ("Miyako Strait", 126.5, 25.4, 240.0),
    ("Osumi Strait", 130.8, 30.8, 130.0),
    ("Tokara Strait", 129.8, 29.6, 150.0),
    ("Bashi / Luzon Channel", 121.4, 20.5, 250.0),
    ("Florida Straits", -80.8, 24.1, 180.0),
    ("Yucatan Channel", -85.7, 21.7, 180.0),
    ("Windward Passage", -73.8, 20.0, 120.0),
    ("Mona Passage", -67.8, 18.2, 120.0),
    ("Strait of Sicily", 11.8, 37.3, 180.0),
    ("Gulf of Oman", 59.5, 24.4, 280.0),
    ("Mozambique Channel", 41.5, -17.0, 420.0),
    ("Torres Strait", 142.5, -10.1, 180.0),
    ("Bass Strait", 146.5, -39.8, 240.0),
    ("Kuril Chain Gap", 150.5, 46.5, 520.0),
    ("Aleutian Chain Gap", -174.0, 52.0, 650.0),
    ("North Channel (Irish Sea)", -5.5, 55.0, 80.0),
    ("St. George's Channel", -5.8, 52.2, 110.0),
]


def lonlat_to_xyz(lon_deg, lat_deg):
    lon = np.radians(lon_deg)
    lat = np.radians(lat_deg)
    clat = np.cos(lat)
    return np.stack([clat * np.cos(lon), clat * np.sin(lon), np.sin(lat)], axis=-1)


def xyz_to_lonlat(xyz):
    x, y, z = xyz[..., 0], xyz[..., 1], np.clip(xyz[..., 2], -1.0, 1.0)
    lat = np.degrees(np.arcsin(z))
    lon = np.degrees(np.arctan2(y, x))
    return lon, lat


def haversine_km(lon1, lat1, lon2, lat2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def generate_icosahedron_points(freq):
    """Generate uniform geodesic grid vertices on the unit sphere by subdividing an icosahedron."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    verts = np.array([
        [-1,  phi, 0], [ 1,  phi, 0], [-1, -phi, 0], [ 1, -phi, 0],
        [ 0, -1,  phi], [ 0,  1,  phi], [ 0, -1, -phi], [ 0,  1, -phi],
        [ phi, 0, -1], [ phi, 0,  1], [-phi, 0, -1], [-phi, 0,  1],
    ], dtype=np.float64)
    verts /= np.linalg.norm(verts, axis=1, keepdims=True)

    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]

    pts = []
    for i0, i1, i2 in faces:
        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
        for a in range(freq + 1):
            for b in range(freq + 1 - a):
                c = freq - a - b
                p = (a * v0 + b * v1 + c * v2) / freq
                pts.append(p)
    pts = np.array(pts, dtype=np.float64)
    pts /= np.linalg.norm(pts, axis=1, keepdims=True)
    # Deduplicate shared face edges/vertices
    keys = np.round(pts * 1e6).astype(np.int64)
    _, unique_idx = np.unique(keys, axis=0, return_index=True)
    return pts[np.sort(unique_idx)]


def in_any_box(lon, lat, boxes):
    for x0, y0, x1, y1 in boxes:
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            return True
    return False


def classify_polygon_tier(iso3, poly):
    """Return 0 for mainland/primary exclave, 1 for overseas polygon."""
    if iso3 not in MAINLAND_BBOXES:
        return 0
    c = poly.representative_point()
    return 0 if in_any_box(c.x, c.y, MAINLAND_BBOXES[iso3]) else 1


def extract_rings(geom, simplify_tol=0.04):
    """Extract simplified exterior polygon rings as list of [[lon, lat], ...] with tier info."""
    polys = []
    if isinstance(geom, Polygon):
        polys = [geom]
    elif isinstance(geom, MultiPolygon):
        polys = list(geom.geoms)
    out = []
    for p in polys:
        sp = p.simplify(simplify_tol, preserve_topology=True)
        if sp.is_empty:
            continue
        sub_polys = [sp] if isinstance(sp, Polygon) else list(sp.geoms)
        for q in sub_polys:
            if q.is_empty or q.area < 1e-4:
                continue
            coords = list(q.exterior.coords)
            if len(coords) < 4:
                continue
            out.append((q, [[round(x, 2), round(y, 2)] for x, y in coords]))
    return out


def sample_polygon_boundary(poly, step_km=32.0):
    """Sample points along a polygon's exterior boundary at roughly step_km spacing."""
    coords = list(poly.exterior.coords)
    if len(coords) < 2:
        return []
    samples = []
    accum = 0.0
    samples.append((coords[0][0], coords[0][1]))
    for i in range(1, len(coords)):
        x0, y0 = coords[i - 1]
        x1, y1 = coords[i]
        d = haversine_km(x0, y0, x1, y1)
        if d <= 0:
            continue
        if accum + d >= step_km:
            n_steps = max(1, int((accum + d) // step_km))
            for k in range(1, n_steps + 1):
                t = (k * step_km - accum) / d
                if 0.0 < t <= 1.0:
                    samples.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
            accum = (accum + d) - n_steps * step_km
        else:
            accum += d
    return samples


def segment_crosses_land(lon1, lat1, lon2, lat2, land_tree, land_geoms):
    """Check if the shortest geodesic segment between two points intersects any land polygon."""
    # Handle antimeridian cleanly by splitting into two planar segments if |dlon| > 180
    dlon = lon2 - lon1
    if abs(dlon) <= 180.0:
        segs = [LineString([(lon1, lat1), (lon2, lat2)])]
    else:
        if lon1 > 0 and lon2 < 0:
            lon2_ext = lon2 + 360.0
            t = (180.0 - lon1) / (lon2_ext - lon1)
            lat_m = lat1 + t * (lat2 - lat1)
            segs = [
                LineString([(lon1, lat1), (180.0, lat_m)]),
                LineString([(-180.0, lat_m), (lon2, lat2)]),
            ]
        else:
            lon1_ext = lon1 + 360.0
            t = (180.0 - lon2) / (lon1_ext - lon2)
            lat_m = lat2 + t * (lat1 - lat2)
            segs = [
                LineString([(lon1, lat1), (-180.0, lat_m)]),
                LineString([(180.0, lat_m), (lon2, lat2)]),
            ]
    for seg in segs:
        for idx in land_tree.query(seg):
            if land_geoms[idx].intersects(seg):
                return True
    return False


def is_in_marginal_sea_exclusion(lon, lat):
    """Exclude semi-enclosed/marginal seas from Open-Ocean Sink T so min-cut can reach outer chokepoints."""
    # Arctic Ocean north of 65N
    if lat >= 65.0:
        return True
    # Norwegian Sea / Greenland Sea / Barents Sea (north of GIUK-N ~60N, between -35 and 60E)
    if lat >= 60.0 and -38.0 <= lon <= 65.0:
        return True
    # Mediterranean, Black Sea, Red Sea, Persian Gulf, Baltic, North Sea
    if 30.0 <= lat <= 66.0 and -6.0 <= lon <= 45.0:
        return True
    if 12.0 <= lat <= 31.0 and 32.0 <= lon <= 57.0:
        return True
    # East Asian Marginal Seas (Sea of Okhotsk, Sea of Japan, Yellow, East China, South China)
    if 43.0 <= lat <= 62.0 and 135.0 <= lon <= 162.0:  # Okhotsk
        return True
    if 34.0 <= lat <= 52.0 and 127.0 <= lon <= 142.0:  # Sea of Japan
        return True
    if 21.0 <= lat <= 41.0 and 117.0 <= lon <= 130.0:  # Yellow / East China
        return True
    if 0.0 <= lat <= 24.0 and 99.0 <= lon <= 122.0:    # South China / Java / Sulu
        return True
    # Gulf of Mexico, Caribbean, Hudson Bay, Baffin Bay, Gulf of St. Lawrence
    if 9.0 <= lat <= 31.0 and -98.0 <= lon <= -60.0:
        return True
    if 45.0 <= lat <= 65.0 and -95.0 <= lon <= -55.0:
        return True
    # Bering Sea (north of Aleutians ~52N)
    if lat >= 52.0 and (lon >= 162.0 or lon <= -157.0):
        return True
    return False


def build_land_bitmask(land_tree, land_geoms, width=2880, height=1440):
    """Build a 0.125-degree packed bitmask of land cells for sub-millisecond worker visibility tests."""
    # Use vectorized grid sampling via rasterized bounding boxes per polygon
    mask = np.zeros((height, width), dtype=np.uint8)
    dx = 360.0 / width
    dy = 180.0 / height
    for geom in land_geoms:
        minx, miny, maxx, maxy = geom.bounds
        ix0 = max(0, int((minx + 180.0) / dx))
        ix1 = min(width - 1, int((maxx + 180.0) / dx))
        iy0 = max(0, int((90.0 - maxy) / dy))
        iy1 = min(height - 1, int((90.0 - miny) / dy))
        if ix1 < ix0 or iy1 < iy0:
            continue
        pgeom = prep(geom)
        for iy in range(iy0, iy1 + 1):
            lat = 90.0 - (iy + 0.5) * dy
            for ix in range(ix0, ix1 + 1):
                if mask[iy, ix]:
                    continue
                lon = -180.0 + (ix + 0.5) * dx
                if pgeom.contains(Point(lon, lat)):
                    mask[iy, ix] = 1
    packed = np.packbits(mask.ravel())
    return packed.tobytes()


def main():
    t0 = time.time()
    print("[1/7] Loading Natural Earth 1:50m countries...")
    with open(NE_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    countries = []
    iso_to_idx = {}
    all_land_polys = []       # list of Polygon (includes canal blockers)
    poly_owner = []           # (country_idx, tier) for each land polygon, or (-1, 0) for canal blocker

    # Normalize features
    used_iso = set()
    for feat in raw["features"]:
        props = feat["properties"]
        adm0 = props.get("ADM0_A3", "")
        iso_eh = props.get("ISO_A3_EH", "-99")
        iso = iso_eh if (iso_eh and iso_eh != "-99") else adm0
        if iso in used_iso or adm0 in ("IOA", "ATC"):
            iso = adm0
        used_iso.add(iso)

        name = props.get("NAME_LONG") or props.get("NAME") or iso
        if iso == "USA":
            name = "United States"
        elif iso == "GBR":
            name = "United Kingdom"
        elif iso == "RUS":
            name = "Russia"
        elif iso == "KOR":
            name = "South Korea"
        elif iso == "PRK":
            name = "North Korea"
        elif iso == "COD":
            name = "DR Congo"
        elif iso == "COG":
            name = "Republic of the Congo"
        elif iso == "CZE":
            name = "Czechia"
        elif iso == "MKD":
            name = "North Macedonia"
        elif iso == "TUR":
            name = "Turkey"
        elif iso == "IRN":
            name = "Iran"
        elif iso == "SYR":
            name = "Syria"
        elif iso == "VNM":
            name = "Vietnam"
        elif iso == "LAO":
            name = "Laos"
        elif iso == "VEN":
            name = "Venezuela"
        elif iso == "BOL":
            name = "Bolivia"
        elif iso == "TZA":
            name = "Tanzania"

        sov_a3 = props.get("SOV_A3", iso)
        sovereign = SOV_TO_ISO.get(sov_a3, sov_a3 if len(sov_a3) == 3 and not sov_a3[2].isdigit() else iso)
        is_overseas_feat = 1 if (sovereign != iso and sov_a3 in SOV_TO_ISO) else 0

        geom = shape(feat["geometry"])
        if not geom.is_valid:
            geom = geom.buffer(0)

        cidx = len(countries)
        iso_to_idx[iso] = cidx

        # Classify individual polygons into mainland (tier=0) vs embedded overseas (tier=1)
        # Standalone overseas features (e.g. GRL, FRO, PRI) keep their own coasts in tier=0
        # so they always act as crisp coastal anchors; parent-sovereign inheritance uses isOverseas + sov.
        raw_polys = [geom] if isinstance(geom, Polygon) else list(geom.geoms)
        mainland_polys = []
        for rp in raw_polys:
            if rp.is_empty:
                continue
            tier = classify_polygon_tier(iso, rp)
            all_land_polys.append(rp)
            poly_owner.append((cidx, tier))
            if tier == 0:
                mainland_polys.append(rp)

        # Compute clean display centroid on largest mainland polygon (or largest overall)
        cent_candidates = mainland_polys if mainland_polys else raw_polys
        largest_p = max(cent_candidates, key=lambda p: p.area)
        rp_pt = largest_p.representative_point()

        # Simplified render rings tagged with tier
        render_rings = []
        for q, ring in extract_rings(geom, simplify_tol=0.035):
            tier = classify_polygon_tier(iso, q)
            render_rings.append({"t": tier, "c": ring})

        countries.append({
            "idx": cidx,
            "iso3": iso,
            "name": name,
            "sovereign": sovereign,
            "isOverseas": is_overseas_feat,
            "centroid": [round(rp_pt.x, 2), round(rp_pt.y, 2)],
            "landlocked": 1,  # updated after ocean graph connectivity
            "rings": render_rings,
        })

    # Add permanent artificial canal blockers (Suez, Panama, Kiel, Corinth)
    for blocker in ARTIFICIAL_CANAL_BLOCKERS:
        all_land_polys.append(blocker)
        poly_owner.append((-1, 0))

    land_tree = STRtree(all_land_polys)
    print(f"    Loaded {len(countries)} countries, {len(all_land_polys)} land polygons ({time.time()-t0:.1f}s)")

    print("[2/7] Sampling coastline guard points & MRBM coastal clusters...")
    # Sample coastline points per country & tier for:
    # (a) fast spherical MRBM distance calculation & missile ring rendering
    # (b) coastal land guard points in Spherical Delaunay triangulation
    coast_samples_by_ct = defaultdict(list)  # (cidx, tier) -> [(lon, lat), ...]
    land_guard_pts = []     # [(lon, lat, cidx, tier), ...]

    for poly, (cidx, tier) in zip(all_land_polys, poly_owner):
        if cidx < 0:
            # Canal blocker guard points
            for lon, lat in sample_polygon_boundary(poly, step_km=25.0):
                land_guard_pts.append((lon, lat, -1, 0))
            continue
        pts = sample_polygon_boundary(poly, step_km=36.0)
        for lon, lat in pts:
            coast_samples_by_ct[(cidx, tier)].append((lon, lat))
            land_guard_pts.append((lon, lat, cidx, tier))

    # Deduplicate land guard points slightly (18 km min spacing) to keep Delaunay clean
    lg_arr = np.array([[p[0], p[1]] for p in land_guard_pts], dtype=np.float64)
    lg_xyz = lonlat_to_xyz(lg_arr[:, 0], lg_arr[:, 1])
    lg_tree = cKDTree(lg_xyz)
    # Keep thinned guard points (every ~22 km)
    keep_lg = np.ones(len(land_guard_pts), dtype=bool)
    min_chord_guard = 2.0 * math.sin(22.0 / (2.0 * EARTH_RADIUS_KM))
    for i in range(len(land_guard_pts)):
        if not keep_lg[i]:
            continue
        nbrs = lg_tree.query_ball_point(lg_xyz[i], min_chord_guard)
        for j in nbrs:
            if j > i:
                keep_lg[j] = False
    thinned_lg = [land_guard_pts[i] for i in range(len(land_guard_pts)) if keep_lg[i]]
    thinned_lg_xyz = lg_xyz[keep_lg]
    print(f"    Coastline guard points: {len(thinned_lg)} (from {len(land_guard_pts)}) ({time.time()-t0:.1f}s)")

    # Build fast KDTree of all coastline points for distance-to-land lookup
    all_coast_tree = cKDTree(thinned_lg_xyz)

    print("[3/7] Generating 3-tier adaptive spherical ocean mesh on S^2...")
    def filter_ocean_points(xyz_pts):
        lons, lats = xyz_to_lonlat(xyz_pts)
        keep_idx = []
        for i in range(len(xyz_pts)):
            pt = Point(float(lons[i]), float(lats[i]))
            is_land = False
            for pidx in land_tree.query(pt):
                if all_land_polys[pidx].contains(pt):
                    is_land = True
                    break
            if not is_land:
                keep_idx.append(i)
        return xyz_pts[keep_idx], lons[keep_idx], lats[keep_idx]

    # Tier 3 (f=192, ~40 km) in choke regions within 170 km of coast
    pts_f3 = generate_icosahedron_points(192)
    lons3, lats3 = xyz_to_lonlat(pts_f3)
    # Fast pre-filter: in choke region AND within ~185 km of coastline
    chord_185 = 2.0 * math.sin(185.0 / (2.0 * EARTH_RADIUS_KM))
    d3, _ = all_coast_tree.query(pts_f3, workers=-1)
    mask3 = d3 <= chord_185
    in_choke = np.array([
        mask3[i] and in_any_box(lons3[i], lats3[i], CHOKE_REGIONS)
        for i in range(len(pts_f3))
    ], dtype=bool)
    ocean3_xyz, _, _ = filter_ocean_points(pts_f3[in_choke])

    # Tier 2 (f=96, ~80 km) globally within 480 km of coast
    pts_f2 = generate_icosahedron_points(96)
    chord_480 = 2.0 * math.sin(480.0 / (2.0 * EARTH_RADIUS_KM))
    d2, _ = all_coast_tree.query(pts_f2, workers=-1)
    ocean2_xyz, _, _ = filter_ocean_points(pts_f2[d2 <= chord_480])

    # Tier 1 (f=48, ~160 km) global pelagic ocean
    pts_f1 = generate_icosahedron_points(48)
    ocean1_xyz, _, _ = filter_ocean_points(pts_f1)

    # Also ensure every strait basin endpoint has an exact ocean node nearby (deduplicated)
    strait_seed_set = []
    seen_seeds = set()
    for st in STRAIT_REGISTRY:
        for bx, by in (st["basinA"], st["basinB"]):
            key = (round(bx, 3), round(by, 3))
            if key not in seen_seeds:
                seen_seeds.add(key)
                strait_seed_set.append(lonlat_to_xyz(bx, by))
    strait_seed_xyz = np.array(strait_seed_set, dtype=np.float64)

    # Combine tiers with spacing deduplication (preferring finest tier)
    kept_xyz_list = [strait_seed_xyz]
    tree_cur = cKDTree(strait_seed_xyz)

    def add_tier(cand_xyz, min_dist_km):
        nonlocal tree_cur
        if len(cand_xyz) == 0:
            return
        min_chord = 2.0 * math.sin(min_dist_km / (2.0 * EARTH_RADIUS_KM))
        dists, _ = tree_cur.query(cand_xyz, workers=-1)
        new_pts = cand_xyz[dists >= min_chord]
        if len(new_pts) > 0:
            kept_xyz_list.append(new_pts)
            tree_cur = cKDTree(np.vstack(kept_xyz_list))

    add_tier(ocean3_xyz, 28.0)
    add_tier(ocean2_xyz, 58.0)
    add_tier(ocean1_xyz, 118.0)

    ocean_xyz = np.vstack(kept_xyz_list)
    n_ocean = len(ocean_xyz)
    ocean_lons, ocean_lats = xyz_to_lonlat(ocean_xyz)
    print(f"    Adaptive ocean nodes: {n_ocean} (T3={len(ocean3_xyz)}, T2={len(ocean2_xyz)}, T1={len(ocean1_xyz)}) ({time.time()-t0:.1f}s)")

    print("[4/7] Computing Spherical Delaunay Triangulation & Dual Voronoi walls...")
    # Triangulate ocean + thinned land-guard points on S^2 via 3D ConvexHull
    combined_xyz = np.vstack([ocean_xyz, thinned_lg_xyz])
    hull = ConvexHull(combined_xyz)
    simplices = hull.simplices  # (M, 3)

    # Compute exact spherical circumcenter for each simplex triangle
    p0 = combined_xyz[simplices[:, 0]]
    p1 = combined_xyz[simplices[:, 1]]
    p2 = combined_xyz[simplices[:, 2]]
    normals = np.cross(p1 - p0, p2 - p0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms = np.where(norms < 1e-12, 1.0, norms)
    circ = normals / norms
    # Orient outward so dot(circ, p0) > 0
    dots = np.sum(circ * p0, axis=1)
    circ[dots < 0] *= -1.0

    # Map every ocean-ocean Delaunay edge (u, v) -> list of adjacent simplex indices [s1, s2]
    # Also map ocean node -> touching land guard country/tier via ocean-land Delaunay edges!
    edge_simplices = defaultdict(list)
    node_touching_ct = defaultdict(set)  # ocean_node -> set of (cidx, tier)

    for sidx, (a, b, c) in enumerate(simplices):
        for u, v in ((a, b), (b, c), (c, a)):
            if u < n_ocean and v < n_ocean:
                key = (u, v) if u < v else (v, u)
                edge_simplices[key].append(sidx)
            elif u < n_ocean and v >= n_ocean:
                _, _, cidx, tier = thinned_lg[v - n_ocean]
                if cidx >= 0:
                    node_touching_ct[u].add((cidx, tier))
            elif v < n_ocean and u >= n_ocean:
                _, _, cidx, tier = thinned_lg[u - n_ocean]
                if cidx >= 0:
                    node_touching_ct[v].add((cidx, tier))

    # Filter ocean-ocean edges against exact 50m land polygons (eliminates canals & peninsula jumps!)
    print(f"    Filtering {len(edge_simplices)} candidate Delaunay ocean edges against 50m land...")
    raw_edges = []
    for (u, v), s_list in edge_simplices.items():
        if len(s_list) != 2:
            continue
        lon1, lat1 = float(ocean_lons[u]), float(ocean_lats[u])
        lon2, lat2 = float(ocean_lons[v]), float(ocean_lats[v])
        if segment_crosses_land(lon1, lat1, lon2, lat2, land_tree, land_geoms=all_land_polys):
            continue

        # Dual Voronoi barrier endpoints
        c1 = circ[s_list[0]]
        c2 = circ[s_list[1]]
        c1_lon, c1_lat = xyz_to_lonlat(c1)
        c2_lon, c2_lat = xyz_to_lonlat(c2)

        # Determine if either triangle contains a land-guard vertex (coastal anchor!)
        def simplex_land_country(sidx):
            for idx in simplices[sidx]:
                if idx >= n_ocean:
                    _, _, cidx, _ = thinned_lg[idx - n_ocean]
                    if cidx >= 0:
                        return cidx
            return -1

        anc1 = simplex_land_country(s_list[0])
        anc2 = simplex_land_country(s_list[1])

        # Exact dual Voronoi length in nautical miles
        dot_c = float(np.clip(np.dot(c1, c2), -1.0, 1.0))
        dual_nm = EARTH_RADIUS_NM * math.acos(dot_c)
        dot_uv = float(np.clip(np.dot(ocean_xyz[u], ocean_xyz[v]), -1.0, 1.0))
        primal_nm = EARTH_RADIUS_NM * math.acos(dot_uv)
        # Guard degenerate near-zero dual edges on co-circular quads
        dual_nm = max(0.4, min(dual_nm, 2.2 * max(primal_nm, 1.0)))

        raw_edges.append({
            "u": u, "v": v,
            "len_nm": dual_nm,
            "d1": (float(c1_lon), float(c1_lat)),
            "d2": (float(c2_lon), float(c2_lat)),
            "anc1": anc1, "anc2": anc2,
            "strait_id": -1,
            "flags": 0,
        })

    print(f"    Surviving navigable Voronoi ocean edges: {len(raw_edges)} ({time.time()-t0:.1f}s)")

    print("[5/7] Injecting & verifying explicit narrow natural strait portals...")
    ocean_kdtree = cKDTree(ocean_xyz)
    existing_edge_map = {}
    pre_adj = defaultdict(list)
    for idx, e in enumerate(raw_edges):
        key = (e["u"], e["v"]) if e["u"] < e["v"] else (e["v"], e["u"])
        existing_edge_map[key] = idx
        pre_adj[e["u"]].append((e["v"], idx))
        pre_adj[e["v"]].append((e["u"], idx))

    import heapq
    def short_natural_path(src_u, dst_v, max_dist_km):
        if src_u == dst_v:
            return []
        dist_map = {src_u: 0.0}
        parent = {src_u: (None, -1)}
        pq = [(0.0, src_u)]
        while pq:
            d, cur = heapq.heappop(pq)
            if d > dist_map.get(cur, 1e18):
                continue
            if d > max_dist_km:
                return None
            if cur == dst_v:
                path_edges = []
                p = cur
                while parent[p][0] is not None:
                    path_edges.append(parent[p][1])
                    p = parent[p][0]
                return path_edges
            for nb, eidx in pre_adj[cur]:
                step_km = haversine_km(
                    float(ocean_lons[cur]), float(ocean_lats[cur]),
                    float(ocean_lons[nb]), float(ocean_lats[nb]),
                )
                nd = d + step_km
                if nd <= max_dist_km and nd < dist_map.get(nb, 1e18):
                    dist_map[nb] = nd
                    parent[nb] = (cur, eidx)
                    heapq.heappush(pq, (nd, nb))
        return None

    strait_meta = []
    injected_count = 0
    natural_count = 0
    for sid, st in enumerate(STRAIT_REGISTRY):
        w_km = st["width_km"]
        w_nm = round(w_km / KM_PER_NM, 2)
        hardened = 1 if w_km < 30.0 else 0
        narrow_neutral = 1 if w_nm < 24.0 else 0

        ancA = st["anchorA"]
        ancB = st["anchorB"]
        mid_lon = (ancA[0] + ancB[0]) / 2.0
        mid_lat = (ancA[1] + ancB[1]) / 2.0

        strait_meta.append({
            "id": sid,
            "name": st["name"],
            "widthNm": w_nm,
            "widthKm": w_km,
            "anchorA": [ancA[0], ancA[1]],
            "anchorB": [ancB[0], ancB[1]],
            "isoA": ancA[2],
            "isoB": ancB[2],
            "mid": [round(mid_lon, 2), round(mid_lat, 2)],
            "hardened": hardened,
        })

        if st["inject_portal"]:
            xyzA = lonlat_to_xyz(*st["basinA"])
            xyzB = lonlat_to_xyz(*st["basinB"])
            _, u = ocean_kdtree.query(xyzA)
            _, v = ocean_kdtree.query(xyzB)
            u, v = int(u), int(v)
            if u == v:
                _, idxs = ocean_kdtree.query(xyzB, k=2)
                v = int(idxs[1])
            direct_km = haversine_km(st["basinA"][0], st["basinA"][1], st["basinB"][0], st["basinB"][1])
            nat_path = short_natural_path(u, v, max_dist_km=max(120.0, direct_km * 2.3))
            if nat_path is not None and len(nat_path) > 0:
                # Already naturally navigable in Voronoi mesh: tag narrowest path edge instead of creating a parallel duplicate!
                natural_count += 1
                narrowest_eidx = min(nat_path, key=lambda ei: raw_edges[ei]["len_nm"])
                raw_edges[narrowest_eidx]["flags"] |= (1 if hardened else 0) | (2 if narrow_neutral else 0)
                continue
            key = (u, v) if u < v else (v, u)
            flags = (1 if hardened else 0) | (2 if narrow_neutral else 0) | 4
            cA = iso_to_idx.get(ancA[2], -1)
            cB = iso_to_idx.get(ancB[2], -1)
            edge_obj = {
                "u": u, "v": v,
                "len_nm": max(0.3, w_nm),
                "d1": (ancA[0], ancA[1]),
                "d2": (ancB[0], ancB[1]),
                "anc1": cA, "anc2": cB,
                "strait_id": sid,
                "flags": flags,
            }
            injected_count += 1
            if key in existing_edge_map:
                raw_edges[existing_edge_map[key]] = edge_obj
            else:
                existing_edge_map[key] = len(raw_edges)
                raw_edges.append(edge_obj)
                pre_adj[u].append((v, existing_edge_map[key]))
                pre_adj[v].append((u, existing_edge_map[key]))
    print(f"    Strait portals: {injected_count} injected (pinched), {natural_count} already naturally open (zero duplicates)")

    # Tag naturally connected ocean edges near wide straits with narrow_neutral flag if needed
    # and check connected components so we keep ONLY the main global ocean component!
    print("[6/7] Extracting main global ocean connected component & verifying topology...")
    adj = defaultdict(list)
    for e in raw_edges:
        adj[e["u"]].append(e["v"])
        adj[e["v"]].append(e["u"])

    # Seed BFS from mid-Atlantic (lon=-30, lat=20)
    _, seed_node = ocean_kdtree.query(lonlat_to_xyz(-30.0, 20.0))
    seed_node = int(seed_node)
    visited = np.zeros(n_ocean, dtype=bool)
    q = deque([seed_node])
    visited[seed_node] = True
    while q:
        curr = q.popleft()
        for nb in adj[curr]:
            if not visited[nb]:
                visited[nb] = True
                q.append(nb)

    kept_old_ids = np.where(visited)[0]
    old_to_new = np.full(n_ocean, -1, dtype=np.int32)
    old_to_new[kept_old_ids] = np.arange(len(kept_old_ids), dtype=np.int32)
    n_final = len(kept_old_ids)
    print(f"    Global ocean component: {n_final} / {n_ocean} nodes (excluded {n_ocean - n_final} inland sea nodes e.g. Caspian)")

    # Verify key enclosed seas are connected to global ocean (Black Sea, Baltic, Persian Gulf, Red Sea, Okhotsk)
    check_seas = [
        ("Black Sea", 34.0, 43.0),
        ("Sea of Azov", 37.2, 46.0),
        ("Baltic Sea", 19.5, 56.5),
        ("Mediterranean", 15.0, 35.0),
        ("Persian Gulf", 51.5, 26.5),
        ("Red Sea", 38.5, 20.0),
        ("Sea of Okhotsk", 148.0, 54.0),
        ("Sea of Japan", 135.0, 40.0),
        ("Barents Sea", 40.0, 72.0),
        ("Gulf of St. Lawrence", -62.0, 48.0),
        ("Caspian Sea (MUST BE EXCLUDED)", 51.0, 41.0),
    ]
    for sname, slon, slat in check_seas:
        _, idx = ocean_kdtree.query(lonlat_to_xyz(slon, slat))
        in_global = bool(visited[int(idx)])
        print(f"      Sea check [{sname:30s}]: {'CONNECTED' if in_global else 'DISCONNECTED'}")

    # Verify artificial canals are NOT direct shortcuts (BFS hop count must be large)
    def bfs_hops(lonA, latA, lonB, latB):
        _, a = ocean_kdtree.query(lonlat_to_xyz(lonA, latA))
        _, b = ocean_kdtree.query(lonlat_to_xyz(lonB, latB))
        a, b = int(a), int(b)
        dist = {a: 0}
        dq = deque([a])
        while dq:
            cur = dq.popleft()
            if cur == b:
                return dist[cur]
            if dist[cur] >= 35:
                return 35
            for nb in adj[cur]:
                if nb not in dist:
                    dist[nb] = dist[cur] + 1
                    dq.append(nb)
        return -1

    for cname, pA, pB in [
        ("Suez Canal (Med <-> Red Sea)", (32.3, 32.0), (33.1, 28.8)),
        ("Panama Canal (Carib <-> Pac)", (-79.9, 10.2), (-79.5, 8.1)),
        ("Kiel Canal (North <-> Baltic)", (8.3, 54.2), (10.7, 54.5)),
        ("Corinth Canal (W <-> E)", (22.3, 38.2), (23.7, 37.7)),
    ]:
        h = bfs_hops(pA[0], pA[1], pB[0], pB[1])
        print(f"      Canal block check [{cname:30s}]: hops={h} ({'BLOCKED OK' if h >= 8 else 'WARNING LEAK!'})")

    # Remap nodes & edges to compact 0..n_final-1
    final_xyz = ocean_xyz[kept_old_ids]
    final_lons, final_lats = xyz_to_lonlat(final_xyz)

    # Distance to nearest land & nearest country for each final ocean node
    d_chord, nearest_lg_idx = all_coast_tree.query(final_xyz, workers=-1)
    dist_land_km = 2.0 * EARTH_RADIUS_KM * np.arcsin(np.clip(d_chord / 2.0, 0.0, 1.0))

    # Sink eligibility (true open global pelagic ocean)
    sink_eligible = np.zeros(n_final, dtype=np.uint8)
    for i in range(n_final):
        if dist_land_km[i] >= 720.0 and not is_in_marginal_sea_exclusion(float(final_lons[i]), float(final_lats[i])):
            sink_eligible[i] = 1
    print(f"    Open-ocean Sink-eligible nodes: {int(sink_eligible.sum())} / {n_final}")

    # Filter & remap edges
    final_edges = []
    for e in raw_edges:
        nu = int(old_to_new[e["u"]])
        nv = int(old_to_new[e["v"]])
        if nu < 0 or nv < 0 or nu == nv:
            continue
        final_edges.append((nu, nv, e))
    n_edges = len(final_edges)
    print(f"    Final navigable ocean edges: {n_edges}")

    # Map coastal ocean nodes per (countryIdx, tier)
    # Include both Delaunay land-neighbor touch AND close-proximity coastal guard (< 95 km without crossing other land)
    country_coast_main = defaultdict(set)
    country_coast_over = defaultdict(set)
    for old_u in kept_old_ids:
        nu = int(old_to_new[old_u])
        for cidx, tier in node_touching_ct.get(int(old_u), ()):
            # Verify the ocean node isn't way too far (e.g. > 220 km across open sea)
            if dist_land_km[nu] <= 220.0:
                if tier == 0:
                    country_coast_main[cidx].add(nu)
                else:
                    country_coast_over[cidx].add(nu)

    # Guarantee every non-landlocked coastal sample point attaches to its nearest global ocean node if within 55 km
    final_ocean_tree = cKDTree(final_xyz)
    chord_55 = 2.0 * math.sin(55.0 / (2.0 * EARTH_RADIUS_KM))
    for (cidx, tier), pts in coast_samples_by_ct.items():
        if not pts:
            continue
        arr = np.array(pts, dtype=np.float64)
        cxyz = lonlat_to_xyz(arr[:, 0], arr[:, 1])
        dists, oidxs = final_ocean_tree.query(cxyz)
        for d, oi in zip(dists, oidxs):
            if d <= chord_55:
                if tier == 0:
                    country_coast_main[cidx].add(int(oi))
                else:
                    country_coast_over[cidx].add(int(oi))

    # Update landlocked flag per country
    for c in countries:
        cidx = c["idx"]
        has_coast = len(country_coast_main[cidx]) > 0 or len(country_coast_over[cidx]) > 0
        c["landlocked"] = 0 if has_coast else 1

    # Sanity check landlocked detection on key countries
    for test_iso in ("CHE", "AUT", "KAZ", "RUS", "CHN", "IRN", "USA", "CAN", "GBR", "FRA", "SGP"):
        if test_iso in iso_to_idx:
            c = countries[iso_to_idx[test_iso]]
            print(f"      Country {test_iso}: landlocked={c['landlocked']} coastMain={len(country_coast_main[c['idx']])} coastOver={len(country_coast_over[c['idx']])}")

    # Build compact coastal sample arrays per (countryIdx, tier) for sub-15ms MRBM distance & ring rendering
    # Thin slightly per country to ~42 km spacing
    coast_main_pts = []
    coast_over_pts = []
    min_chord_sample = 2.0 * math.sin(42.0 / (2.0 * EARTH_RADIUS_KM))

    def thin_pts(pts):
        if not pts:
            return []
        arr = np.array(pts, dtype=np.float64)
        xyz = lonlat_to_xyz(arr[:, 0], arr[:, 1])
        tr = cKDTree(xyz)
        keep = np.ones(len(pts), dtype=bool)
        for i in range(len(pts)):
            if not keep[i]:
                continue
            for j in tr.query_ball_point(xyz[i], min_chord_sample):
                if j > i:
                    keep[j] = False
        return [[round(float(arr[i, 0]), 2), round(float(arr[i, 1]), 2)] for i in range(len(pts)) if keep[i]]

    total_samples = 0
    for c in countries:
        cidx = c["idx"]
        m_pts = thin_pts(coast_samples_by_ct.get((cidx, 0), []))
        o_pts = thin_pts(coast_samples_by_ct.get((cidx, 1), []))
        coast_main_pts.append(m_pts)
        coast_over_pts.append(o_pts)
        total_samples += len(m_pts) + len(o_pts)
    print(f"    Thinned coastal MRBM sample points: {total_samples}")

    print("[7/7] Packing land bitmask & compressed binary graph...")
    land_bitmask = build_land_bitmask(land_tree, all_land_polys, width=2880, height=1440)

    # Pack binary payload:
    # Header (little-endian):
    #   magic 'MGM1' (4B)
    #   n_nodes (uint32), n_edges (uint32), bm_w (uint16), bm_h (uint16)
    # Arrays:
    #   nodeLon (int16 * n_nodes)
    #   nodeLat (int16 * n_nodes)
    #   nodeDistLandKm (uint16 * n_nodes)
    #   nodeSinkEligible (uint8 * n_nodes)
    #   edgeU (uint16 * n_edges)
    #   edgeV (uint16 * n_edges)
    #   edgeLenNm10 (uint16 * n_edges)
    #   edgeDualLon1 (int16 * n_edges)
    #   edgeDualLat1 (int16 * n_edges)
    #   edgeDualLon2 (int16 * n_edges)
    #   edgeDualLat2 (int16 * n_edges)
    #   edgeAnc1 (int16 * n_edges)
    #   edgeAnc2 (int16 * n_edges)
    #   edgeStraitId (int16 * n_edges)
    #   edgeFlags (uint8 * n_edges)
    #   landBitmask (uint8 * (bm_w*bm_h//8))
    assert n_final < 65535, f"Node count {n_final} exceeds uint16 max!"

    node_lon_i16 = np.round(final_lons * 100.0).astype("<i2")
    node_lat_i16 = np.round(final_lats * 100.0).astype("<i2")
    node_dland_u16 = np.clip(np.round(dist_land_km), 0, 65535).astype("<u2")

    edge_u = np.array([x[0] for x in final_edges], dtype="<u2")
    edge_v = np.array([x[1] for x in final_edges], dtype="<u2")
    edge_len10 = np.clip(np.round([x[2]["len_nm"] * 10.0 for x in final_edges]), 1, 65535).astype("<u2")
    edge_dlon1 = np.round([x[2]["d1"][0] * 100.0 for x in final_edges]).astype("<i2")
    edge_dlat1 = np.round([x[2]["d1"][1] * 100.0 for x in final_edges]).astype("<i2")
    edge_dlon2 = np.round([x[2]["d2"][0] * 100.0 for x in final_edges]).astype("<i2")
    edge_dlat2 = np.round([x[2]["d2"][1] * 100.0 for x in final_edges]).astype("<i2")
    edge_anc1 = np.array([x[2]["anc1"] for x in final_edges], dtype="<i2")
    edge_anc2 = np.array([x[2]["anc2"] for x in final_edges], dtype="<i2")
    edge_sid = np.array([x[2]["strait_id"] for x in final_edges], dtype="<i2")
    edge_flags = np.array([x[2]["flags"] for x in final_edges], dtype="<u1")

    buf = bytearray()
    buf += b"MGM1"
    buf += struct.pack("<IIHH", n_final, n_edges, 2880, 1440)
    buf += node_lon_i16.tobytes()
    buf += node_lat_i16.tobytes()
    buf += node_dland_u16.tobytes()
    buf += sink_eligible.astype("<u1").tobytes()
    buf += edge_u.tobytes()
    buf += edge_v.tobytes()
    buf += edge_len10.tobytes()
    buf += edge_dlon1.tobytes()
    buf += edge_dlat1.tobytes()
    buf += edge_dlon2.tobytes()
    buf += edge_dlat2.tobytes()
    buf += edge_anc1.tobytes()
    buf += edge_anc2.tobytes()
    buf += edge_sid.tobytes()
    buf += edge_flags.tobytes()
    buf += land_bitmask

    compressed = zlib.compress(bytes(buf), level=9)
    with open(OUT_BIN_ZLIB, "wb") as f:
        f.write(compressed)

    # Save metadata JSON (countries + rings + coast node lists + coast MRBM sample points + straits + landmarks)
    meta_countries = []
    for c in countries:
        cidx = c["idx"]
        meta_countries.append({
            "iso3": c["iso3"],
            "name": c["name"],
            "sov": c["sovereign"],
            "ov": c["isOverseas"],
            "cen": c["centroid"],
            "ll": c["landlocked"],
            "cm": sorted(country_coast_main[cidx]),
            "co": sorted(country_coast_over[cidx]),
            "sm": coast_main_pts[cidx],
            "so": coast_over_pts[cidx],
            "r": c["rings"],
        })

    meta = {
        "countries": meta_countries,
        "straits": strait_meta,
        "landmarks": [
            {"name": n, "lon": lo, "lat": la, "radKm": rk}
            for n, lo, la, rk in NAMED_GAP_LANDMARKS
        ],
    }
    meta_bytes = json.dumps(meta, separators=(",", ":")).encode("utf-8")
    meta_comp = zlib.compress(meta_bytes, level=9)
    with open(OUT_META_JSON, "wb") as f:
        f.write(meta_bytes)
    with open(OUT_META_JSON + ".zlib", "wb") as f:
        f.write(meta_comp)

    print(f"Done in {time.time() - t0:.1f}s!")
    print(f"  Graph binary: raw={len(buf)/1e6:.2f} MB, zlib={len(compressed)/1e6:.2f} MB, base64~={len(compressed)*4/3/1e6:.2f} MB")
    print(f"  Meta JSON:    raw={len(meta_bytes)/1e6:.2f} MB, zlib={len(meta_comp)/1e6:.2f} MB, base64~={len(meta_comp)*4/3/1e6:.2f} MB")
    total_b64 = (len(compressed) + len(meta_comp)) * 4 / 3 / 1e6
    print(f"  Estimated combined inlined data payload: {total_b64:.2f} MB (target < 10 MB!)")


if __name__ == "__main__":
    main()
