# GURS - extract of Address Register (Register naslovov)

[Register naslovov](https://podatki.gov.si/dataset/register-naslovov) (prenos podatkov: [Javni geodetski podatki](https://ipi.eprostor.gov.si/jgp/data))

Struktura datoteke [addresses.csv](addresses.csv):

| Stolpec               | Pomen                              | Tip     | NULL?    | Vir                    | Opomba                                       |
|-----------------------|------------------------------------|---------|----------|------------------------|----------------------------------------------|
| `postZZZS`            | Poštna številka in naziv, PK :key: | string  | NOT NULL | ZZZS xlsx              |                                              |
| `addressZZZS`         | Ulica in hišna številka PK :key:   | string  | NOT NULL | ZZZS xlsx              |                                              |
| `lat`                 | Geografska širina naslova          | decimal | NOT NULL | GURS Register naslovov | 5 decimalk, cca 1m natančnost                |
| `lon`                 | Geografska dolžina naslova         | decimal | NOT NULL | GURS Register naslovov | 5 decimalk, cca 1m natančnost                |
| `street`              | Ime ulice                          | string  | NOT NULL | GURS Register naslovov | Vsebuje ime naselja kjer ni uličnega sistema |
| `streetAlt`           | Ime ulice dvojezično (IT/HU)       | string  | NULL     | GURS Register naslovov | Se (še?) ne uporablja                        |
| `housenumber`         | Hišna številka                     | int     | NOT NULL | GURS Register naslovov |                                              |
| `housenumberAppendix` | Dodatek k hišni številki           | string  | NOT NULL | GURS Register naslovov |                                              |
| `city`                | Ime naselja                        | string  | NOT NULL | GURS Register naslovov |                                              |
| `cityAlt`             | Ime naselja dvojezično (IT/HU)     | string  | NULL     | GURS Register naslovov | Se (še?) ne uporablja                        |
| `municipalityPart`    | Del občine sedeža inštitucije      | string  | NULL     | GURS Register naslovov | Ožji del občine                              |
| `municipality`        | Ime občine                         | string  | NOT NULL | GURS Register naslovov |                                              |
| `zipCode`             | Poštna številka                    | int     | NOT NULL | GURS Register naslovov |                                              |
| `zipName`             | Naziv pošte                        | string  | NOT NULL | GURS Register naslovov |                                              |
| `statisticalRegion`   | Ime statistične regije             | string  | NOT NULL | GURS Register naslovov |                                              |

It is generated from the list of ZZZS addresses in [addresses-zzzs.csv](addresses-zzzs.csv) using:

```
$ geocode csv --in addresses-zzzs.csv --out addresses.csv --zipCol 1 --addressCol 2 --appendAll
INF Loading address data source="Register of addresses, GURS" from=embedded date=2026-12-26T06:26:12.000+01:00 age=30h35m38s
INF Geocoded CSV successRate=98.84% success=1362 total=1378 errors=16 time=551.980917ms inputFile=addresses-zzzs.csv outputFile=addresses.csv
```

Where the `geocode` tool is not installed, [`update.py`](../update.py) sends the same file to the geocoding REST service configured in `GEOCODECSV_URL` (`POST /geocodecsv`, with the options above as query parameters) and stores its answer, which is the file the tool would write.
