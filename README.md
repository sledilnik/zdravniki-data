# Podatki o razpoložljivosti zdravnikov

[![Doctors update](https://github.com/sledilnik/zdravniki-data/actions/workflows/update.yaml/badge.svg)](https://github.com/sledilnik/zdravniki-data/actions/workflows/update.yaml)

## How to run scripts

___
Trigger the [update workflow](https://github.com/sledilnik/zdravniki-data/actions/workflows/update.yaml) or to run it locally run in this folder:

1. `python3 -m venv venv` or `virtualenv -p python3 venv`
1. `source venv/bin/activate`
1. `pip install -r requirements.txt`
1. `python update.py`

___

## Potek obdelave

Obdelavo požene workflow [update.yaml](.github/workflows/update.yaml): štirikrat dnevno, ob spremembi `update.py` in ročno. Skripta [update.py](update.py) prenese vire, jih združi in zapiše rezultate, bot pa nato commita spremembe v `zzzs/`, `csv/` in `gurs/`.

```mermaid
flowchart TD
    subgraph viri["Zunanji viri"]
        srcXlsx["ZZZS: seznami zdravnikov (xlsx)"]
        srcCat["ZZZS API: izvajalci po dejavnosti"]
        srcAll["ZZZS API: vsi izvajalci"]
        srcBook["ZZZS: lokacije zdravstvenih delavcev (xlsx)"]
        srcRiz["ZZZS: RIZDDZ (bpi.zip)"]
        srcSheet["Google Sheet: Overrides"]
        srcRpe["GURS RPE (orodje geocode)"]
    end

    subgraph surovo["zzzs/ – surovi podatki"]
        rawXlsx[("LLLL/MM/datum_skupina.xlsx")]
        rawCat[("institutions-by-category.csv")]
        rawAll[("institutions-all.csv")]
        rawBook[("LLLL/MM/datum_LokacijeZdrDelavcevOC.xlsx")]
        rawRiz[("rizddz.xml")]
    end

    subgraph pomozne["csv/ – pomožne datoteke"]
        outBook[("address-book.csv")]
        outOver[("overrides.csv<br/>overrides-deduplicated.csv")]
        outNoInst[("doctors-without-institution.csv")]
        outStats[("stats-overrides*.csv")]
    end

    subgraph gurs["gurs/ – geokodirani naslovi"]
        geoInst[("addresses.csv")]
        geoOver[("addresses-overrides-geocoded.csv")]
    end

    subgraph izhod["csv/ – glavna rezultata"]
        outDoctors[("doctors.csv")]
        outInst[("institutions.csv")]
    end

    subgraph odjemalci["Odjemalci"]
        web["Spletno mesto zdravniki.sledilnik.org<br/>(sledilnik/zdravniki)"]
    end

    srcXlsx -->|download_zzzs_xlsx_files| rawXlsx
    srcRiz -->|download_zzzs_RIZDDZ| rawRiz
    srcBook -->|download_zzzs_address_book| rawBook
    rawBook --> outBook
    srcAll -->|get_zzzs_api_data_all| rawAll
    srcCat -->|get_zzzs_api_data_by_category| rawCat
    srcSheet --> outOver

    rawCat --> idMap(["get_zzzs_id_map<br/>naziv → zzzsSt + ročni missing_zzzsid"])
    rawXlsx --> convert(["convert_to_csv"])
    idMap --> convert
    convert --> outNoInst

    outOver --> overrides(["append_overrides"])
    convert -->|"zdravniki"| overrides
    overrides --> outStats

    convert -->|"naslovi ustanov"| geocode(["geocode_addresses"])
    overrides -->|"naslovi iz popravkov"| geocode
    rawAll -->|"naslovi"| geocode
    outBook -->|"naslovi"| geocode
    srcRpe --> geocode
    geocode --> geoInst
    geocode --> geoOver

    convert -->|"ustanove"| geodata(["add_gurs_geodata"])
    overrides -->|"zdravniki s popravki"| geodata
    geoInst --> geodata
    geoOver --> geodata
    geodata --> outDoctors
    geodata -->|"ustanove"| apiData(["add_zzzs_api_data"])
    rawCat -->|"zzzsSt, telefon, splet"| apiData
    apiData --> outInst

    outDoctors -->|"raw.githubusercontent.com, veja main"| web
    outInst --> web
    web -.->|"Sporoči napako (Google obrazec)"| srcSheet
```

* `doctors.csv` in `institutions.csv` se med obdelavo večkrat prepišeta na mestu; diagram kaže logično zaporedje, ne vsakega zapisa na disk.
* Zdravnik dobi `id_inst` samo prek ujemanja naziva ustanove iz xlsx z nazivom v API-ju ali z ročnim vnosom v `missing_zzzsid`. Brez ujemanja pristane v `doctors-without-institution.csv`.
* Uporabi se najnovejši xlsx vsake od skupin `zdravniki`, `zobozdravniki`, `ginekologi` in `v-dodatnih-ambulantah`.
* `rizddz.xml` se samo arhivira; `institutions-all.csv` in `address-book.csv` prispevata le naslove za geokodiranje.
* Če orodje `geocode` ni nameščeno (workflow ga ne namešča), se geokodiranje preskoči in se uporabita obstoječi datoteki v `gurs/`.
* Ob spremembi vsebine se zapišeta `csv/doctors.csv.timestamp` in `csv/institutions.csv.timestamp`.
* Spletno mesto [zdravniki.sledilnik.org](https://zdravniki.sledilnik.org) (koda v [sledilnik/zdravniki](https://github.com/sledilnik/zdravniki)) bere `doctors.csv`, `institutions.csv` in obe datoteki `.timestamp` neposredno z veje `main`, zato je vsak commit bota takoj viden uporabnikom. Prijave prek »Sporoči napako« pošilja z Google obrazcem; od tam pridejo popravki v list Overrides.

## Viri

### ZZZS

* :white_check_mark: xlsx [Seznami zdravnikov, ki so lahko osebni zdravniki](https://zavarovanec.zzzs.si/izbira-in-zamenjava-osebnega-zdravnika/seznami-zdravnikov/)
* :white_check_mark: API [Izvajalci zdravstvenih storitev po dejavnosti](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/)
  * [Splošna ambulanta](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&key=Splo%C5%A1na%20ambulanta)
  * [Otroški in šolski dispanzer](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&key=Otro%C5%A1ki%20in%20%C5%A1olski%20dispanzer)
  * [Zobozdravstvo za odrasle](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&key=Zobozdravstvo%20za%20odrasle)
  * [Zobozdravstvo za mladino](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&key=Zobozdravstvo%20za%20mladino)
  * [Zobozdravstvo za študente](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&key=Zobozdravstvo%20za%20%C5%A1tudente)
  * [Dispanzer za ženske](https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&key=Dispanzer%20za%20%C5%BEenske)
  * Saved to [zzzs/institutions-by-category.csv](zzzs/institutions-by-category.csv)
* :white_check_mark: API [Izvajalci zdravstvenih storitev](https://api.zzzs.si/covid-sledilnik)
  * Saved to [zzzs/institutions-all.csv](zzzs/institutions-all.csv)
* :white_check_mark: RIZDDZ [Register izvajalcev zdravstvene dejavnosti](http://api.zzzs.si/ZZZS/pao/bpi.nsf/index)
  * Saved to [zzzs/rizddz.xml](zzzs/rizddz.xml)

### NIJZ

* :question: Potencialno: [Izvajalci zdravstvene dejavnosti](https://www.nijz.si/podatki/izvajalci-zdravstvene-dejavnosti)

### ZZS (Zdravniška zbornica Slovenije)

* :question: Potencialno: [Javni iskalnik zdravnikov in zobozdravnikov](https://www.zdravniskazbornica.si/informacije-publikacije-in-analize/javni-iskalnik-zdravnikov-in-zobozdravnikov)
* :question: Potencialno: Register zdravnikov ([metapodatki](https://www.zdravniskazbornica.si/docs/default-source/default-document-library/register-zdravnikov.pdf))
* :question: Potencialno: Ostale [informacije javnega značaja](https://www.zdravniskazbornica.si/informacije-publikacije-in-analize/informacije-javnega-znacaja)

### GURS

* :white_check_mark: [Register Prostorskih Enot (RPE)](https://podatki.gov.si/dataset/register-prostorskih-enot)
  * Extract saved to [gurs/addresses.csv](gurs/addresses.csv)
  * Description [gurs/README.md](gurs/README.md)

## Podatki

### Shema

```mermaid
erDiagram
    institutions }o--|{ doctors : "id_inst"
    dict_doctors |o--o{ doctors : "type"
    doctors |o--o| overrides_deduplicated : "doctor, type, id_inst"
    overrides_deduplicated ||--|{ overrides : "združitev po ključu"
    zzzs_institutions_by_category |o..o| institutions : "naziv = name"
    gurs_addresses |o..o{ institutions : "pošta in naslov iz xlsx"
    gurs_addresses_overrides_geocoded |o..o{ doctors : "post, address, city iz popravka"

    doctors {
        string doctor PK
        enum type PK, FK
        string id_inst PK, FK "lahko prazen"
        enum accepts
        decimal availability
        decimal load
        date date_override
        string note_override
        enum accepts_override
        decimal availability_override
        string phone
        string website
        string email
        string orderform
        string address
        string post
        string city
        string municipalityPart
        string municipality
        decimal lat
        decimal lon
    }
    institutions {
        string id_inst "ni vedno enoličen"
        int zzzsSt
        string name
        string unit
        string address
        string post
        string city
        string municipalityPart
        string municipality
        decimal lat
        decimal lon
        string phone
        string website
    }
    dict_doctors {
        string id PK
        string description
        string description-sl
    }
    overrides {
        string doctor FK
        enum type FK
        string id_inst FK
        date date_override
        string note_override
        enum accepts_override
        decimal availability_override
        string address
        string city
        string post
        string phone
        string website
        string email
        string orderform
    }
    overrides_deduplicated {
        string doctor PK, FK
        enum type PK, FK
        string id_inst PK, FK
    }
    zzzs_institutions_by_category {
        int zzzsSt
        string naziv
        string naslov
        string posta
        string tel
        string splStran
    }
    gurs_addresses {
        string postZZZS PK
        string addressZZZS PK
        decimal lat
        decimal lon
    }
    gurs_addresses_overrides_geocoded {
        string postOver PK
        string addressOver PK
        string cityOver PK
        decimal lat
        decimal lon
    }
```

* Polne črte so ključi v objavljenih datotekah `csv/`, črtkane so združevanja med obdelavo po nazivu oziroma naslovu.
* Imena entitet ustrezajo datotekam: `doctors` je [csv/doctors.csv](csv/doctors.csv), `gurs_addresses` je [gurs/addresses.csv](gurs/addresses.csv), `zzzs_institutions_by_category` je [zzzs/institutions-by-category.csv](zzzs/institutions-by-category.csv) in tako naprej.
* `overrides_deduplicated` ima iste stolpce kot `overrides`, le eno vrstico na ključ: novejše neprazne vrednosti prepišejo starejše. Izjema so `address`, `city` in `post`: prevzamejo se skupaj iz novejše vrstice, če je v njej izpolnjen vsaj eden, zato lahko prazno polje izbriše starejšo vrednost.
* `id_inst` je niz: ZZZS številka ali ročna koda za razdeljene izvajalce (`ozgkr`, `zdlce` …).
* V `doctors.csv` je `doctor`, `type`, `id_inst` logični ključ, po katerem `update.py` združuje popravke. `id_inst` je prazen, kadar se naziv ustanove ne ujema z API-jem; takrat kombinacija ni nujno enolična.
* V `institutions.csv` `id_inst` ni vedno enoličen: izvajalec, ki je v xlsx naveden z več enotami ali naslovi, ima več vrstic (na primer `179839` in `4431237`). Zdravnik s takim `id_inst` se zato ujema z več vrsticami ustanove.
* `type` lahko vsebuje `gp-f` (dodatna ambulanta), ki je ni v `dict-doctors.csv`.
* Spletno mesto od teh datotek bere samo `doctors.csv` in `institutions.csv` (ter njuni datoteki `.timestamp`).

### Inštitucije

Struktura datoteke [institutions.csv](csv/institutions.csv):

| Stolpec            | Pomen                                 | Tip     | NULL?    | Vir                 | Opomba                                      |
|--------------------|---------------------------------------|---------|----------|---------------------|---------------------------------------------|
| `id_inst`          | :key:ID                               | string  | NOT NULL | ZZZS API            | zzzsSt iz ZZZS API-ja (ali nadomestek). Ni vedno enoličen: več enot ali naslovov istega izvajalca |
| `zzzsSt`           | ZZZS ID                               | int     | NULL     | ZZZS API            | Nekateri vnosi ga še nimajo                 |
| `name`             | Ime inštitucije                       | string  | NOT NULL | NIJZ xlsx           |                                             |
| `unit`             | ZZZS enota                            | string  | NOT NULL | NIJZ xlsx           | ni uporabljen, bo verjetno opuščen          |
| `address`          | Naslov sedeža inštitucije             | string  | NOT NULL | NIJZ xlsx, GURS RPE | Ulični naslov. Iz RPE če geocoding uspe, sicer iz xlsx |
| `post`             | Pošta sedeža inštitucije              | string  | NOT NULL | NIJZ xlsx, GURS RPE | Poštna številka in naziv poštnega okoliše. Iz RPE če geocoding uspe, sicer iz xlsx |
| `city`             | Naselje sedeža inštitucije            | string  | NULL     | GURS RPE            | Ime naselja, če geocoding uspe              |
| `municipalityPart` | Del občine sedeža inštitucije         | string  | NULL     | GURS RPE            | Mestna, vaška četrt, krajevna skupnost, če geocoding uspe |
| `municipality`     | Občina sedeža inštitucije             | string  | NOT NULL | GURS RPE            | Bi šlo lahko v šifrant, če geocoding uspe, sicer "???"    |
| `lat`              | Geografska širina sedeža inštitucije  | decimal | NULL     | GURS RPE            | 5 decimalk, cca 1m natančnost, če geocoding uspe          |
| `lon`              | Geografska dolžina sedeža inštitucije | decimal | NULL     | GURS RPE            | 5 decimalk, cca 1m natančnost, če geocoding uspe          |
| `phone`            | Telefon sedeža inštitucije            | string  | NULL     | ZZZS API            | Lahko jih je več, ločenih z vejicami        |
| `website`          | Spletno mesto sedeža inštitucije      | string  | NULL     | ZZZS API            | Lahko jih je več, ločenih z vejicami        |

### Zdravniki

Struktura datoteke [doctors.csv](csv/doctors.csv):

| Stolpec                 | Pomen                                      | Tip     | NULL?    | Vir       | Opomba                                      |
|-------------------------|--------------------------------------------|---------|----------|-----------|---------------------------------------------|
| `doctor`                | :key:Ime zdravnika                         | string  | NOT NULL | ZZZS xlsx | ALL CAPS pretvorjen v `.title()` case. Pri *Ambulantah za neopredeljene* hardcoded |
| `type`                  | :key:Vrsta zdravnika FK `dict-doctors.csv` | enum    | NOT NULL | ZZZS xlsx |                                             |
| `id_inst`               | :key:ID, FK na `institutions.csv`          | string  | NULL     |           | zzzsSt iz ZZZS API-ja. Prazen, če se naziv ustanove ne ujema z API-jem |
| `accepts`               | Ali sprejema nove paciente (y/n)           | enum    | NOT NULL | ZZZS xlsx |                                             |
| `availability`          | Obseg zaposlitve (delež v tej ambulanti)   | decimal | NOT NULL | ZZZS xlsx |                                             |
| `load`                  | Glavarinski količnik                       | decimal | NOT NULL | ZZZS xlsx | Preračunan na 100% obseg zaposlitve. Pri *Ambulantah za neopredeljene* število oseb |
| `date_override`         | Datum popravka preko Sporoči napako        | date    | NULL     | ReportErr |                                             |
| `note_override`         | Opomba popravka za prikaz                  | string  | NULL     | ReportErr |                                             |
| `accepts_override`      | Popravek: sprejema paciente                | enum    | NULL     | ReportErr |                                             |
| `availability_override` | Popravek: obseg zaposlitve/delež v amb.    | decimal | NULL     | ReportErr |                                             |
| `phone`                 | Telefon ambulante                          | string  | NULL     | ReportErr | Lahko jih je več, ločenih z vejicami        |
| `website`               | Spletno mesto ambulante/inštitucije        | string  | NULL     | ReportErr | Lahko jih je več, ločenih z vejicami        |
| `email`                 | E-pošta ambulante                          | string  | NULL     | ReportErr |                                             |
| `orderform`             | Spletni naslov za naročanje                | string  | NULL     | ReportErr |                                             |
| `address`               | Naslov ambulante                           | string  | NULL     | ReportErr, GURS RPE | Ulični naslov. Iz RPE če geocoding uspe, sicer iz GSheeta |
| `post`                  | Pošta ambulante                            | string  | NULL     | ReportErr, GURS RPE | Poštna številka in naziv poštnega okoliše. Iz RPE če geocoding uspe, sicer iz GSheeta |
| `city`                  | Naselje ambulante                          | string  | NULL     | GURS RPE  | Ime naselja, če geocoding uspe, sicer iz GSheeta |
| `municipalityPart`      | Del občine ambulante                       | string  | NULL     | GURS RPE  | Mestna, vaška četrt, krajevna skupnost      |
| `municipality`          | Občina ambulante                           | string  | NULL     | GURS RPE  | Bi šlo lahko v šifrant, če geocoding uspe, sicer "???" |
| `lat`                   | Geografska širina ambulante                | decimal | NULL     | GURS RPE  | 5 decimalk, cca 1m natančnost               |
| `lon`                   | Geografska dolžina ambulante               | decimal | NULL     | GURS RPE  | 5 decimalk, cca 1m natančnost               |

Popravki preko ReportErr se uvozijo iz [overrides.csv](csv/overrides.csv).

 
### Šifranti

Struktura datoteke [dict-doctors.csv](csv/dict-doctors.csv):

| Stolpec          | Pomen                        | Tip    | NULL?    | Vir | Opomba |
|------------------|------------------------------|--------|----------|-----|--------|
| `id`             | ID vrste zdravnika, PK :key: | string | NOT NULL |     |        |
| `description`    | Opis vrste zdravnika (EN)    | string | NOT NULL |     |        |
| `description-sl` | Opis vrste zdravnika (SL)    | string | NOT NULL |     |        |
