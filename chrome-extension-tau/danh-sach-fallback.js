// Danh sach 100 tau nhung san (fallback khi server local chua co GET /api/danh-sach)
const FALLBACK_VESSELS = [
 {
  "mmsi": "574710294",
  "name": "P1 LUOI 82 B12 75",
  "shipid": 6659092
 },
 {
  "mmsi": "574565562",
  "name": "RAP GHE 38 A25",
  "shipid": 7065150
 },
 {
  "mmsi": "574014764",
  "name": "VINASHINE 666",
  "shipid": 7652596
 },
 {
  "mmsi": "574403259",
  "name": "THUAN TRUNG 16",
  "shipid": 9517162
 },
 {
  "mmsi": "574999010",
  "name": "VIETSOVPETRO 01",
  "shipid": 899430
 },
 {
  "mmsi": "574997979",
  "name": "HUY: HOANG34",
  "shipid": 9514959
 },
 {
  "mmsi": "574014137",
  "name": "VUNGTAU 2011",
  "shipid": 10077095
 },
 {
  "mmsi": "574101845",
  "name": "SONG THUONG 12",
  "shipid": 9367515
 },
 {
  "mmsi": "574404735",
  "name": "AN TA Y 22",
  "shipid": 11207106
 },
 {
  "mmsi": "574014059",
  "name": "TAN CANG P7",
  "shipid": 5915547
 },
 {
  "mmsi": "574014309",
  "name": "SEACAT",
  "shipid": 10674255
 },
 {
  "mmsi": "574015342",
  "name": "MINH PHU 26",
  "shipid": 10033106
 },
 {
  "mmsi": "574006490",
  "name": "SAI GON SEA",
  "shipid": 11022977
 },
 {
  "mmsi": "574004650",
  "name": "ODIN",
  "shipid": 6096256
 },
 {
  "mmsi": "574002392",
  "name": "SANG 2 CAO 1 C22 C35",
  "shipid": 6958364
 },
 {
  "mmsi": "574700712",
  "name": "LR C36 BIEN DAO",
  "shipid": 10206896
 },
 {
  "mmsi": "995746165",
  "name": "V2",
  "shipid": 10761828
 },
 {
  "mmsi": "574095449",
  "name": "49-100TRAN+100THANG",
  "shipid": 9608231
 },
 {
  "mmsi": "574101671",
  "name": "SG 9885",
  "shipid": 10728528
 },
 {
  "mmsi": "574111311",
  "name": "VT 071",
  "shipid": 7168256
 },
 {
  "mmsi": "574077067",
  "name": "VUNGTAU 01",
  "shipid": 736522
 },
 {
  "mmsi": "574111934",
  "name": "BV 1588",
  "shipid": 7711376
 },
 {
  "mmsi": "574260000",
  "name": "BIENDONG MARINER",
  "shipid": 736808
 },
 {
  "mmsi": "574014698",
  "name": "HAI LINH 19",
  "shipid": 7067516
 },
 {
  "mmsi": "574003860",
  "name": "HAI DUONG 05",
  "shipid": 457809
 },
 {
  "mmsi": "574594652",
  "name": "P3 TH TRANG A37E3",
  "shipid": 10096281
 },
 {
  "mmsi": "574300300",
  "name": "SANG 2 C22",
  "shipid": 7697210
 },
 {
  "mmsi": "574568973",
  "name": "TAI.. THUAN LOI E34",
  "shipid": 11251640
 },
 {
  "mmsi": "574403333",
  "name": "SG.10257",
  "shipid": 9555748
 },
 {
  "mmsi": "574796045",
  "name": "HONG PHUC PHUONG NHI",
  "shipid": 10596543
 },
 {
  "mmsi": "574003410",
  "name": "NGOC LONG 02",
  "shipid": 726998
 },
 {
  "mmsi": "574114074",
  "name": "TAU 10",
  "shipid": 10682219
 },
 {
  "mmsi": "574401876",
  "name": "DONG THAP MUOI 09",
  "shipid": 7566345
 },
 {
  "mmsi": "574004870",
  "name": "HONG DUC 01",
  "shipid": 674009
 },
 {
  "mmsi": "574005240",
  "name": "HAI DUONG 36",
  "shipid": 738639
 },
 {
  "mmsi": "574624949",
  "name": "P4 TH TRANG A37E3",
  "shipid": 8482297
 },
 {
  "mmsi": "574999788",
  "name": "LXNOI 788 E21",
  "shipid": 9198114
 },
 {
  "mmsi": "574568688",
  "name": "63_RAP_A26",
  "shipid": 8742826
 },
 {
  "mmsi": "574014859",
  "name": "CDT3000",
  "shipid": 8262810
 },
 {
  "mmsi": "574111314",
  "name": "CANO VT 074",
  "shipid": 11300781
 },
 {
  "mmsi": "574015401",
  "name": "VUNG TAU 2025-01",
  "shipid": 10307478
 },
 {
  "mmsi": "574110201",
  "name": "SAI GON WATER BUS 3",
  "shipid": 5440300
 },
 {
  "mmsi": "574401507",
  "name": "CAI MEP 20",
  "shipid": 7082005
 },
 {
  "mmsi": "574013827",
  "name": "VISPRING 3668",
  "shipid": 7396825
 },
 {
  "mmsi": "574066056",
  "name": "PTSC RESEARCHER",
  "shipid": 736491
 },
 {
  "mmsi": "574300621",
  "name": "P2 THAO TRANG A37",
  "shipid": 8307692
 },
 {
  "mmsi": "995746998",
  "name": "A1",
  "shipid": 3627610
 },
 {
  "mmsi": "574095342",
  "name": "L _ANH THU D3B37",
  "shipid": 6991375
 },
 {
  "mmsi": "574015156",
  "name": "YEN HUNG",
  "shipid": 9596042
 },
 {
  "mmsi": "574013977",
  "name": "TAN CANG A5",
  "shipid": 837763
 },
 {
  "mmsi": "574114213",
  "name": "TAU LUU TRU NGU DEM",
  "shipid": 11104968
 },
 {
  "mmsi": "574431000",
  "name": "AN PHU OCEAN",
  "shipid": 737003
 },
 {
  "mmsi": "574013066",
  "name": "DUONG DONG 09",
  "shipid": 8726427
 },
 {
  "mmsi": "574075065",
  "name": "TRUONG SA",
  "shipid": 736517
 },
 {
  "mmsi": "574000690",
  "name": "NASICO EAGLE",
  "shipid": 736069
 },
 {
  "mmsi": "574799779",
  "name": "BD97246T PHUONG HONG",
  "shipid": 10659846
 },
 {
  "mmsi": "574101669",
  "name": "SG 8257",
  "shipid": 6129781
 },
 {
  "mmsi": "574014109",
  "name": "HUNG  LONG",
  "shipid": 8789873
 },
 {
  "mmsi": "574113726",
  "name": "INDOCHINA STAR",
  "shipid": 10025554
 },
 {
  "mmsi": "574013832",
  "name": "DONG BAC 22-05",
  "shipid": 8980258
 },
 {
  "mmsi": "574013773",
  "name": "PACIFIC 25",
  "shipid": 6748314
 },
 {
  "mmsi": "574004740",
  "name": "GEO MARINER",
  "shipid": 738254
 },
 {
  "mmsi": "574015493",
  "name": "MINH PHU 28",
  "shipid": 10602205
 },
 {
  "mmsi": "574456762",
  "name": "91   CU",
  "shipid": 9847100
 },
 {
  "mmsi": "574101879",
  "name": "TPL99",
  "shipid": 10854226
 },
 {
  "mmsi": "574014175",
  "name": "VUNG TAU 2018",
  "shipid": 7078823
 },
 {
  "mmsi": "574012608",
  "name": "PTSC GUARDIAN",
  "shipid": 736370
 },
 {
  "mmsi": "574013969",
  "name": "LY SON 01",
  "shipid": 8983180
 },
 {
  "mmsi": "574012722",
  "name": "VINABUNKER 05",
  "shipid": 736389
 },
 {
  "mmsi": "574076066",
  "name": "HAI SON",
  "shipid": 736520
 },
 {
  "mmsi": "995746036",
  "name": "PVGAS 2",
  "shipid": 8179786
 },
 {
  "mmsi": "574952599",
  "name": "VIFISH 24",
  "shipid": null
 },
 {
  "mmsi": "574015069",
  "name": "SG8424",
  "shipid": 11273053
 },
 {
  "mmsi": "574012729",
  "name": "TAN CANG A1",
  "shipid": 736390
 },
 {
  "mmsi": "574113581",
  "name": "REVER SAIGON 1",
  "shipid": 9911494
 },
 {
  "mmsi": "574004930",
  "name": "VIETSUN DYNAMIC",
  "shipid": 122605
 },
 {
  "mmsi": "574003200",
  "name": "PETROLIMEX 20",
  "shipid": 714559
 },
 {
  "mmsi": "574999503",
  "name": "HOANG SA",
  "shipid": 737530
 },
 {
  "mmsi": "574015303",
  "name": "HVS 51.H9",
  "shipid": 9823392
 },
 {
  "mmsi": "574595688",
  "name": "PHUONG DUY",
  "shipid": 9069451
 },
 {
  "mmsi": "574000111",
  "name": "NGO QUYEN",
  "shipid": 897143
 },
 {
  "mmsi": "574006240",
  "name": "HAI DUONG 136",
  "shipid": 6859682
 },
 {
  "mmsi": "574110179",
  "name": "SAI GON WATER BUS 1",
  "shipid": 5440320
 },
 {
  "mmsi": "574014755",
  "name": "VIET THUAN 12-01",
  "shipid": 7313721
 },
 {
  "mmsi": "574013798",
  "name": "OPEC GAS",
  "shipid": 6884954
 },
 {
  "mmsi": "574006360",
  "name": "PTSC PRIME",
  "shipid": 1842061
 },
 {
  "mmsi": "574402724",
  "name": "BEN CAT 01",
  "shipid": 8944564
 },
 {
  "mmsi": "574086076",
  "name": "BEN DINH 01",
  "shipid": 736539
 },
 {
  "mmsi": "574003190",
  "name": "TC AQUILA",
  "shipid": 4341776
 },
 {
  "mmsi": "574014172",
  "name": "TAN CANG P5",
  "shipid": 5911763
 },
 {
  "mmsi": "574012697",
  "name": "GREEN SKY",
  "shipid": 736383
 },
 {
  "mmsi": "574014008",
  "name": "PHU LOC 05",
  "shipid": 6447110
 },
 {
  "mmsi": "574006220",
  "name": "TAN CANG 63",
  "shipid": 5926609
 },
 {
  "mmsi": "995746167",
  "name": "V4",
  "shipid": 10748494
 },
 {
  "mmsi": "574101632",
  "name": "MY DUNG 18",
  "shipid": 5442751
 },
 {
  "mmsi": "574004560",
  "name": "VNL RUBY",
  "shipid": 731050
 },
 {
  "mmsi": "574113967",
  "name": "AMIRAL EXPLORERS",
  "shipid": 11007410
 },
 {
  "mmsi": "574006250",
  "name": "HAIAN IRIS",
  "shipid": 373634
 },
 {
  "mmsi": "574012971",
  "name": "LONG HUNG 3",
  "shipid": 6841963
 },
 {
  "mmsi": "574004210",
  "name": "TC ROYAL",
  "shipid": 5917882
 }
];
