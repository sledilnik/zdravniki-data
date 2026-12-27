import requests
from bs4 import BeautifulSoup
import urllib.parse
import datetime
from datetime import date
import re
import os
import glob
import pandas as pd
import subprocess
import shutil
import tempfile
import csv
import io
import sheet2csv
import hashlib,time
from dotenv import load_dotenv
from zipfile import ZipFile
from io import BytesIO
import email.utils

load_dotenv()
GOOGLE_API_KEY = os.environ["GOOGLE_API_KEY"]
# Optional: full URL of the geocodecsv REST endpoint, used when the geocode tool is not installed.
GEOCODECSV_URL = os.environ.get("GEOCODECSV_URL", "").strip()
SHEET_OVERRIDES = "1gsIkUsvO-2_atHTsU9UcH2q69Js9PuvskTbtuY3eEWQ"
RANGE_OVERRIDES = "Overrides!A1:AA"

type_map = {
    'SPLOŠNA DEJAVNOST - SPLOŠNA AMBULANTA': 'gp',
    'Splošna dejavnost - splošna ambulanta': 'gp',
    'Amb. specializanta družinske medicine': 'gp',
    'Splošna ambulanta - dodatno 0,5 DMS': 'gp',
    # 'SPLOŠNA AMB. - BOLJŠA DOSTOPNOST DO IOZ': 'gp-x',
    'SPLOŠNA AMBULANTA - DODATNA AMBULANTA': 'gp-f',
    # 'SPLOŠNA AMB. ZA NEOPREDELJENE ZAV. OSEBE': 'gp-f', 
    'SPLOŠNA DEJ.-OTROŠKI IN ŠOLSKI DISPANZER': 'ped',
    'Splošna dej.-otroški in šolski dispanzer': 'ped',
    'OTR. ŠOL. DISP.-BOLJŠA DOSTOPNOST DO IOZ': 'ped-x',
    'ZOBOZDR. DEJAVNOST-ZDRAVLJENJE ODRASLIH': 'den',
    'ZOBOZDR. DEJAVNOST-ZDRAVLJENJE MLADINE': 'den-y',
    'ZOBOZDR. DEJAVNOST-ZDRAVLJENJE ŠTUDENTOV': 'den-s',
    'SPLOŠNA DEJAVNOST - DISPANZER ZA ŽENSKE': 'gyn'
}

typeid_map = {
    302001: 'gp',
    302070: 'gp', # Splošna ambulanta - dodatno 0,5 DMS
    302064: 'gp-x',
    302067: 'gp-f', 
    327009: 'ped',
    327065: 'ped-x',
    404101: 'den',
    404103: 'den-y',
    404105: 'den-s',
    306007: 'gyn',
}

accepts_map = {
    'DA': 'y',
    'NE': 'n'
}

def sha1sum(fname):
    h = hashlib.sha1()
    try:
        with open(fname, 'rb') as f:
            for chunk in iter(lambda: f.read(4096), b''):
                h.update(chunk)
        return h.hexdigest()
    except FileNotFoundError:
        return None

def write_timestamp_file(filename: str, old_hash: str):
    if old_hash != sha1sum(filename):
        with open(f'{filename}.timestamp', 'w', newline='') as f:
            f.write(f'{int(time.time())}\n')


def convert_to_csv(zzzsid_map):
    doctors = []
    for group in ["zdravniki", "zobozdravniki", "ginekologi", "v-dodatnih-ambulantah"]:
        filename = max(glob.glob(f"zzzs/????/??/????-??-??_{group}.xlsx"))
        print(f"Source: {group} - {filename}")

        if group == "zdravniki":
            sheet="Splošna dejavnost"
            skipr=3
        else:
            sheet="Podatki"
            skipr=9
        df = pd.read_excel(io=filename, sheet_name=sheet, skiprows=skipr).dropna(how='all')

        if group == "v-dodatnih-ambulantah":
            print("Converting v dodatnih ambulantah")
            if len(df.columns) == 8:
                print("...introduced with 2023-02-10")
                df.columns = ['unit', 'institutionID', 'name', 'address', 'city', 'typeID', 'type', 'load']
                # TODO: Use the new columns instead of dropping them:
                df.drop(columns=['institutionID', 'typeID'], inplace=True)

                # add missing columns with default values
                df['doctor'] = 'Dodatna ambulanta'
                df['availability'] = None
                df['accepts'] = 'DA'
                
            else:
                raise ValueError(f"Unsupported v-dodatnih-ambulantah source columns! count={len(df.columns)}: {df.columns}")

        elif group == "za-boljšo-dostopnost":
            print("Converting za boljšo dostopnost")
            df.columns = ['unit', 'institutionID', 'name', 'address', 'city', 'doctorID', 'doctor', 'typeID', 'type', 'availability', 'load', 'accepts', 'acceptsOver']
            df['doctor'] = df['doctor'].str.title()

            # TODO: Use the new ID columns instead of dropping them:
            df.drop(columns=['institutionID', 'doctorID', 'typeID', 'acceptsOver'], inplace=True)

        elif group == "zobozdravniki":
            print("Converting dentists list")
            df.columns = ['unit', 'institutionID', 'name', 'address', 'city', 'doctorID', 'doctor', 'typeID', 'type', 'accepts', 'availability', 'load']
            df['doctor'] = df['doctor'].str.title()

            # TODO: Use the new ID columns instead of dropping them:
            df.drop(columns=['institutionID', 'doctorID', 'typeID'], inplace=True)

        else:
            print("Converting doctors list")
            if len(df.columns) in (12, 13, 14, 15, 16):
                print("...version after 2023-02-10")

                if len(df.columns) == 14 or len(df.columns) == 13:
                    print("...version after 2024-05-10: ignore new 'Specializant' column")
                    df.drop(columns=['Specializant'], inplace=True)

                if len(df.columns) == 15:
                    print("...version after 2026-06-22: ignore 3 new columns for now")
                    df.drop(columns=['Zdravnik mora  glede na št. opredeljenih oseb (stolpec M) sprejeti novorojenčke in dojenčke (otroci do enega leta)'], inplace=True)
                    df.drop(columns=['Število opredeljenih oseb  preračunano na 1 tim zaposlitve'], inplace=True)
                    df.drop(columns=['Specializant'], inplace=True)

                if len(df.columns) == 16:
                    print("...version after 2024-07-19: ignore 3 new columns for now")
                    df.drop(columns=['Zdravnik še sprejema zavarovane osebe'], inplace=True)
                    df.drop(columns=['Zdravnik ima v ambulanto družinske medicine vključene dodatne 0,5 diplomirane medicinske sestre in je dolžan sprejemati zavarovane osebe, saj ne dosega dogovorjenega dodatnega števila 300 glavarinskih količnikov na tim (obseg zaposlitve)'], inplace=True)
                    df.drop(columns=['Specializant'], inplace=True)

                df.columns = ['unit', 'institutionID', 'name', 'address', 'city', 'doctorID', 'doctor', 'typeID', 'type', 'accepts', 'availability', 'load']
                df['doctor'] = df['doctor'].str.title()

                # TODO: Use the new ID columns instead of dropping them:
                df.drop(columns=['institutionID', 'doctorID', 'typeID'], inplace=True)

            elif len(df.columns) == 9:
                print("Detected early version, prior to 2023-02-10")
                df.columns = ['unit', 'name', 'address', 'city', 'doctor', 'type', 'availability', 'load', 'accepts']
                df['doctor'] = df['doctor'].str.title()
                # TODO: insert dummy new ID columns if needed.

            else:
                raise ValueError(f"Unsupported za opredeljene source columns! count={len(df.columns)}: {df.columns}")


        df = df.dropna(subset=[c for c in df.columns if c != 'availability'])
        df['doctor'] = df['doctor'].str.strip().replace('\s+', ' ', regex=True)
        df['type'] = df['type'].str.strip().map(type_map)
        df['accepts'] = df['accepts'].str.strip().map(accepts_map)
        df['name'] = df['name'].str.strip()
        df['address'] = df['address'].str.strip()
        df['city'] = df['city'].str.strip()
        df['unit'] = df['unit'].str.strip()
        df['zzzsid'] = df['name'].map(zzzsid_map)
        df = df.reindex(['doctor', 'type', 'zzzsid', 'accepts', 'availability', 'load', 'name', 'address', 'city', 'unit'], axis='columns')
        doctors.append(df)

    doctors = pd.concat(doctors, ignore_index=True)

    institutions = doctors.groupby(['zzzsid', 'name','address','city', 'unit'])['doctor'].apply(list).reset_index()
    institutions.drop("doctor", axis='columns', inplace=True)

    institutions.set_index('zzzsid', inplace=True)
    institutions.index.rename('id_inst', inplace=True)
    institutions.sort_values(by=['name','unit'], inplace=True)
    institutions.to_csv('csv/institutions.csv')

    doctors.drop(['name', 'address', 'city', 'unit'], axis='columns', inplace=True)
    doctors.rename(columns={'zzzsid': 'id_inst'}, inplace=True)
    doctors.sort_values(by=[*doctors], inplace=True) # sort by all columns

    # reindex:
    doctors.set_index(['doctor','type','id_inst'], inplace=True)
    doctors.to_csv('csv/doctors.csv')

    doctors.query('id_inst != id_inst').to_csv('csv/doctors-without-institution.csv')

def append_overrides():
    def is_non_empty(value):
        if pd.isna(value):
            return False
        if isinstance(value, str):
            return value.strip() != ''
        return True

    def deduplicate_overrides(overrides):
        """Merge duplicate override rows per doctor position into a single effective override row."""
        index_columns = ['doctor', 'type', 'id_inst']
        merge_columns = ['note_override', 'accepts_override', 'availability_override', 'address', 'city', 'post', 'phone', 'website', 'email', 'orderform']
        address_columns = ['address', 'city', 'post']
        merged_rows = []
        merged_indexes = []

        overrides = overrides.copy()
        if list(overrides.index.names) != index_columns:
            # Normalize names to keep grouping stable if source CSV/index metadata changes.
            overrides.index = overrides.index.set_names(index_columns)

        if overrides.empty:
            # Preserve columns so downstream joins always provide the override fields.
            return overrides

        for group_key, group in overrides.groupby(level=index_columns, sort=False):
            # Undated rows are treated as the oldest overrides.
            ordered_group = group.sort_values(by='date_override', na_position='first', kind='mergesort')
            merged_row = ordered_group.iloc[0].copy()
            merged_indexes.append(group_key)

            # Apply newer override rows on top of older ones, but only with non-empty override values.
            for _, row in ordered_group.iloc[1:].iterrows():
                for column in merge_columns:
                    if column in address_columns:
                        continue
                    if is_non_empty(row[column]):
                        merged_row[column] = row[column]

                if any(is_non_empty(row[column]) for column in address_columns):
                    for column in address_columns:
                        merged_row[column] = row[column]

            # Keep the most recent override timestamp (pandas max ignores NaT; all-NaT stays NaT).
            merged_row['date_override'] = ordered_group['date_override'].max()
            merged_rows.append(merged_row)

        merged = pd.DataFrame(merged_rows)
        merged.index = pd.MultiIndex.from_tuples(merged_indexes, names=index_columns)
        return merged

    filename = "csv/overrides.csv"
    print(f"Get overrides from GSheet to {filename}")
    try:
        sheet2csv.sheet2csv(id=SHEET_OVERRIDES, range=RANGE_OVERRIDES, api_key=GOOGLE_API_KEY, filename=filename)
    except Exception as e:
        print("Failed to import {}".format(filename))
        raise e

    doctors = pd.read_csv('csv/doctors.csv', index_col=['doctor','type','id_inst'])
    overrides = pd.read_csv('csv/overrides.csv', index_col=['doctor','type','id_inst'], parse_dates=['date_override'])

    overrides_deduplicated = deduplicate_overrides(overrides)
    overrides_deduplicated.to_csv('csv/overrides-deduplicated.csv')

    doctors = doctors.join(overrides_deduplicated)

    doctors.to_csv('csv/doctors.csv')

    used_overrides_accepts=doctors.loc[doctors['accepts_override'].notna() & (doctors['accepts'] != doctors['accepts_override']), ['accepts', 'accepts_override', 'date_override']]
    used_overrides_accepts.sort_values(by=['date_override'], inplace=True)
    print(f"Doctors with used accept override: {len(used_overrides_accepts)}")
    if not used_overrides_accepts.empty:
        with pd.option_context('display.max_rows', None,'display.max_columns', None):
            print(used_overrides_accepts.to_string())

    redundant_overrides_accepts=doctors.loc[doctors['accepts'] == doctors['accepts_override'], ['accepts', 'accepts_override', 'date_override']]
    redundant_overrides_accepts.sort_values(by=['date_override'], inplace=True)
    print(f"Doctors with redundant accept override: {len(redundant_overrides_accepts)}")
    if not redundant_overrides_accepts.empty:
        with pd.option_context('display.max_rows', None,'display.max_columns', None):
            print(redundant_overrides_accepts.to_string())

    overrides.count().to_csv('csv/stats-overrides.csv')
    overrides.groupby(['date_override']).count().to_csv('csv/stats-overrides-by-day.csv')
    overrides.groupby(['note_override','accepts_override'])['accepts_override'].count().to_csv('csv/stats-overrides-accepts.csv')


# Columns of a geocoded file that add_gurs_geodata() reads.
GEOCODED_COLUMNS = ['lat', 'lon', 'street', 'housenumber', 'housenumberAppendix', 'city', 'municipalityPart', 'municipality', 'zipCode', 'zipName']


DECIMAL_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def is_coordinate(text, limit):
    """Whether text is a plain decimal number of degrees within -limit..limit."""
    return bool(DECIMAL_NUMBER.fullmatch(text)) and abs(float(text)) <= limit


def geocoded_csv_problem(source, geocoded):
    """Say why geocoded is not the complete geocoded copy of source (both bytes
    of a CSV file), or return None if it is: the same rows in the same order,
    each followed by the geocoding columns. A row that could not be geocoded
    has lat and lon empty and is valid; any other row must have a latitude and
    a longitude, and at least one row must."""
    try:
        src = list(csv.reader(io.StringIO(source.decode("utf-8"), newline="")))
        # strict: the default reader accepts a quoted field that is never closed, which pandas then refuses.
        out = list(csv.reader(io.StringIO(geocoded.decode("utf-8"), newline=""), strict=True))
    except (UnicodeDecodeError, csv.Error) as e:
        return f"not a readable CSV ({type(e).__name__})"
    if not src:
        return "the input has no header"
    if not out:
        return "it is empty"
    if not geocoded.endswith(b"\n"):
        return "the last row is cut off"

    keys = len(src[0])
    header = out[0]
    if header[:keys] != src[0]:
        return "the header does not start with the input's columns"
    missing = [c for c in GEOCODED_COLUMNS if c not in header[keys:]]
    if missing:
        return "missing columns: " + ", ".join(missing)
    if len(out) != len(src):
        return f"{len(out) - 1} rows for {len(src) - 1} addresses"
    for n, (s, o) in enumerate(zip(src[1:], out[1:]), start=2):
        if len(o) != len(header):
            return f"line {n} has {len(o)} columns, the header has {len(header)}"
        if o[:keys] != s:
            return f"line {n} is not the address on line {n} of the input"

    lat, lon = (keys + header[keys:].index(c) for c in ('lat', 'lon'))
    located = 0
    for n, o in enumerate(out[1:], start=2):
        if not o[lat] and not o[lon]:
            continue  # an address that could not be geocoded
        # Anything else than numbers, e.g. an error text, would be copied into the published files.
        if not is_coordinate(o[lat], 90) or not is_coordinate(o[lon], 180):
            return f"line {n} has no valid latitude and longitude"
        located += 1
    if len(out) > 1 and not located:
        return "no address has coordinates"
    return None


def store_geocoded(infile, outfile, source, geocoded):
    """Write geocoded (bytes) to outfile if it is the complete geocoded copy of
    source, the bytes of infile; otherwise warn and leave outfile as it is.
    The input given back, a part of the file or a malformed one must not
    replace good data: addresses would be lost downstream."""
    problem = geocoded_csv_problem(source, geocoded)
    if problem:
        print(f"::warning::Geocoding {infile} gave an unusable file ({problem}), keeping existing {outfile}.")
        return

    # Written beside outfile and then moved over it, so that a write that fails (e.g. a
    # full disk) cannot leave a part of the file. The name starts with a dot: git ignores it.
    tmpfile = os.path.join(os.path.dirname(outfile), f".{os.path.basename(outfile)}.tmp")
    try:
        with open(tmpfile, "wb") as f:
            f.write(geocoded)
        os.replace(tmpfile, outfile)
    except OSError as e:
        try:
            os.remove(tmpfile)
        except OSError:
            pass
        print(f"::warning::Writing {outfile} failed ({type(e).__name__}), keeping the existing file.")
        return
    print(f"Geocoded {max(len(geocoded.splitlines()) - 1, 0)} rows into {outfile}.")


class GeocodeNotStarted(Exception):
    """The local geocode tool is there but cannot be started."""


def run_geocode_tool(infile, cols):
    """Geocode infile with the local geocode tool. Return (the bytes of the
    file it wrote, None), or (None, what went wrong) if there is no such file.
    Raise GeocodeNotStarted if the tool cannot be started.

    The tool writes into a temporary directory, outside the repository, so
    that a run that fails cannot leave a part of a file in gurs/."""
    try:
        tmpdir = tempfile.mkdtemp()
    except OSError as e:
        return None, f"no temporary directory ({type(e).__name__})"
    try:
        tmpfile = os.path.join(tmpdir, "geocoded.csv")
        args = ["geocode", "csv", "--in", infile, "--out", tmpfile]
        for name, col in cols.items():
            args += [f"--{name}", str(col)]
        try:
            done = subprocess.run(args + ["--appendAll"])
        except OSError as e:
            # e.g. built for another system, or a script whose interpreter is missing
            raise GeocodeNotStarted(type(e).__name__) from e
        if done.returncode != 0:
            return None, f"geocode exited with code {done.returncode}"
        if not os.path.isfile(tmpfile):
            return None, "geocode wrote no file"
        with open(tmpfile, "rb") as f:
            return f.read(), None
    except OSError as e:
        return None, f"the file geocode wrote cannot be read ({type(e).__name__})"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)  # a directory left behind must not stop the update


def geocode_csv(infile, outfile, zipCol, addressCol, cityCol=None):
    """Geocode infile into outfile: with the local geocode tool if installed,
    otherwise with the REST service at GEOCODECSV_URL. Either way outfile is
    replaced only by a complete geocoded file (see store_geocoded); if neither
    is available or the geocoding fails, outfile is left as it is."""
    cols = {"zipCol": zipCol, "addressCol": addressCol}
    if cityCol is not None:
        cols["cityCol"] = cityCol

    try:
        with open(infile, "rb") as f:
            source = f.read()
    except OSError as e:
        print(f"::warning::Geocoding {infile} failed (it cannot be read: {type(e).__name__}), keeping existing {outfile}.")
        return

    why = "geocode not found"
    if shutil.which("geocode"):
        try:
            geocoded, problem = run_geocode_tool(infile, cols)
        except GeocodeNotStarted as e:
            # Go on as if it was not installed.
            why = f"geocode could not be started ({e})"
        else:
            if problem:
                print(f"::warning::Geocoding {infile} failed ({problem}), keeping existing {outfile}.")
            else:
                store_geocoded(infile, outfile, source, geocoded)
            return

    if not GEOCODECSV_URL:
        print(f"{why} and GEOCODECSV_URL not set, skipping.")
        return

    # The messages below must not contain the URL: it is a secret.
    print(f"{why}, geocoding {infile} with the REST service.")
    attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            # The body is the file itself: the service refuses a form upload.
            r = requests.post(
                GEOCODECSV_URL,
                params={**cols, "appendAll": "true"},
                data=source,
                headers={"Content-Type": "text/csv"},
                timeout=(10, 60),
            )
        except requests.RequestException as e:
            print(f"::warning::Geocoding {infile} failed ({type(e).__name__}), keeping existing {outfile}.")
            return
        if r.status_code != 503 or attempt == attempts:
            break
        try:
            delay = min(max(int(r.headers.get("Retry-After", "")), 1), 30)
        except ValueError:
            delay = 5
        print(f"Geocoding service is not ready (503), retrying in {delay} s.")
        time.sleep(delay)

    if r.status_code != 200:
        reason = r.text.strip().splitlines()[0][:200] if r.text.strip() else ""
        print(f"::warning::Geocoding {infile} failed (HTTP {r.status_code} {reason}), keeping existing {outfile}.")
        return

    # A 200 can still be something else than the geocoded file, e.g. a proxy's page.
    if not r.headers.get("Content-Type", "").startswith("text/csv"):
        print(f"::warning::Geocoding {infile} failed (the answer is not text/csv), keeping existing {outfile}.")
        return
    store_geocoded(infile, outfile, source, r.content)


def geocode_addresses():
    xlsxAddresses = pd.read_csv('csv/institutions.csv', usecols=['city','address']).rename(columns={'city':'postZZZS','address':'addressZZZS'})
    apiAddresses = pd.read_csv('zzzs/institutions-all.csv', usecols=['posta','naslov']).rename(columns={'posta':'postZZZS','naslov':'addressZZZS'})
    addressBookAddresses = pd.read_csv('csv/address-book.csv', usecols=['post','address']).rename(columns={'post':'postZZZS','address':'addressZZZS'})
    addresses = pd.concat([xlsxAddresses, apiAddresses, addressBookAddresses], ignore_index=True)

    addresses['postZZZS'] = addresses['postZZZS'].str.upper()
    addresses['addressZZZS'] = addresses['addressZZZS'].str.upper()
    addresses.sort_values(by=['postZZZS','addressZZZS'], inplace=True)
    addresses.drop_duplicates(inplace=True)
    addresses.set_index(['postZZZS','addressZZZS'], inplace=True)

    addresses.to_csv('gurs/addresses-zzzs.csv')

    geocode_csv("gurs/addresses-zzzs.csv", "gurs/addresses.csv", zipCol=1, addressCol=2)

    addresses = pd.read_csv('csv/doctors.csv', usecols=['post', 'address', 'city']).rename(columns={'post':'postOver', 'address':'addressOver', 'city':'cityOver'}).dropna(subset=['postOver','addressOver'])
    addresses.sort_values(by=['postOver', 'addressOver', 'cityOver'], inplace=True)
    addresses.drop_duplicates(inplace=True)
    addresses.set_index(['postOver', 'addressOver', 'cityOver'], inplace=True)
    addresses.to_csv('gurs/addresses-overrides.csv')

    geocode_csv("gurs/addresses-overrides.csv", "gurs/addresses-overrides-geocoded.csv", zipCol=1, addressCol=2, cityCol=3)


def add_gurs_geodata():
    institutions = pd.read_csv('csv/institutions.csv', index_col=['id_inst'])
    dfgeo=pd.read_csv('gurs/addresses.csv', index_col=['postZZZS','addressZZZS'], dtype=str)
    dfgeo.fillna('', inplace=True)
    dfgeo['address'] = dfgeo.apply(lambda x: f'{x.street} {x.housenumber}{x.housenumberAppendix}'.strip() if x.housenumber else x.name[1], axis = 1)
    dfgeo['post'] = dfgeo.apply(lambda x: f'{x.zipCode} {x.zipName}'.strip() if x.zipCode else x.name[0], axis = 1)
    dfgeo['municipality'] = dfgeo.apply(lambda x: x.municipality if x.municipality else '???', axis = 1)

    institutions = institutions.merge(dfgeo[['address','post','city','municipalityPart','municipality','lat','lon']], how = 'left', left_on = ['city','address'], right_index=True, suffixes=['_zzzs', ''])
    institutions.drop(['address_zzzs','city_zzzs'], axis='columns', inplace=True)
    institutions.to_csv('csv/institutions.csv')

    doctors = pd.read_csv('csv/doctors.csv', index_col=['doctor', 'type', 'id_inst'])
    dfgeo=pd.read_csv('gurs/addresses-overrides-geocoded.csv', index_col=['postOver','addressOver','cityOver'], dtype=str)
    dfgeo.fillna('', inplace=True)
    dfgeo['address'] = dfgeo.apply(lambda x: f'{x.street} {x.housenumber}{x.housenumberAppendix}'.strip() if x.housenumber else x.name[1], axis = 1)
    dfgeo['post'] = dfgeo.apply(lambda x: f'{x.zipCode} {x.zipName}'.strip() if x.zipCode else x.name[0], axis = 1)
    dfgeo['city'] = dfgeo.apply(lambda x: x.city if x.city else x.name[2], axis = 1)
    dfgeo['municipality'] = dfgeo.apply(lambda x: x.municipality if x.municipality else '???', axis = 1)

    doctors = doctors.merge(dfgeo[['address','post','city','municipalityPart','municipality','lat','lon']], how = 'left', left_on = ['post','address','city'], right_index=True, suffixes=['Over', ''])
    doctors.drop(['postOver','addressOver','cityOver'], axis='columns', inplace=True)
    doctors.to_csv('csv/doctors.csv')


def get_zzzs_api_data_all():
    # https://api.zzzs.si/covid-sledilnik/0 ... 1600 by pages (of 100 records)
    apiInstitutions = []
    idx = 0
    maxIdx = 1
    while idx < maxIdx:
        print(f"Fetching page from ZZZS API at index: {idx}")
        apiUrl = f"https://api.zzzs.si/covid-sledilnik/{idx}"
        r = requests.get(apiUrl)
        r.raise_for_status()
        j = r.json()
        df = pd.DataFrame.from_dict(j)

        df.drop(['@entryid'], axis='columns', inplace=True)
        df.set_index('zzzsSt', inplace=True)

        apiInstitutions.append(df)

        contentRangeHeader = r.headers['Content-Range']
        contentRangeNumbers = re.findall(r'\d+', contentRangeHeader)
        idx = int(contentRangeNumbers[1])+1
        maxIdx = int(contentRangeNumbers[2])

    df = pd.concat(apiInstitutions).drop_duplicates()
    df.sort_values(by=[*df], inplace=True) # sort by all columns
    df.to_csv('zzzs/institutions-all.csv')


def get_zzzs_api_data_by_category():
    # keys for ZZZS API calls, add as needed, see https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/
    zzzsApiKeys=[
        ('Splošna dejavnost', 'Splošna ambulanta'),
        ('Splošna dejavnost', 'Otroški in šolski dispanzer'),
        ('Zobozdravstvo', 'Zobozdravstvo za odrasle'),
        ('Zobozdravstvo', 'Zobozdravstvo za mladino'),
        ('Zobozdravstvo', 'Zobozdravstvo za študente'),
        ('Splošna dejavnost', 'Dispanzer za ženske')
    ]

    apiInstitutions = []
    for key in zzzsApiKeys:
        print(f"Fetching from ZZZS API: {key}")
        apiUrl = f"https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-dejavnosti/?ajax=1&act=get-izvajalci&type=dejavnosti&lang=0&kat={key[0]}&key={key[1]}"
        r = requests.get(apiUrl)
        r.raise_for_status()
        j = r.json()
        df = pd.DataFrame.from_dict(j)

        df.drop(['@entryid'], axis='columns', inplace=True)
        df.set_index('zzzsSt', inplace=True)

        apiInstitutions.append(df)

    # get also gp-x
    # https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-vrsti-izvajalcev/?ajax=1&act=get-izvajalci&type=vrste&key=Dru%C5%BEinski%2C%20otro%C5%A1ki%20in%20%C5%A1olski%20zdravnik
    zzzsApiKeys=[
        'Dru%C5%BEinski%2C%20otro%C5%A1ki%20in%20%C5%A1olski%20zdravnik'
    ]

    for key in zzzsApiKeys:
        print(f"Fetching from ZZZS API: {key}")
        apiUrl = f"https://www.zzzs.si/zzzs-api/izvajalci-zdravstvenih-storitev/po-vrsti-izvajalcev/?ajax=1&act=get-izvajalci&type=vrste&key={key}"
        r = requests.get(apiUrl)
        r.raise_for_status()
        j = r.json()
        df = pd.DataFrame.from_dict(j)

        df.drop(['@entryid'], axis='columns', inplace=True)
        df.set_index('zzzsSt', inplace=True)

        apiInstitutions.append(df)

    df = pd.concat(apiInstitutions).drop_duplicates()
    df.sort_values(by=[*df], inplace=True) # sort by all columns
    df.to_csv('zzzs/institutions-by-category.csv')

def get_zzzs_id_map():
    df = pd.read_csv('zzzs/institutions-by-category.csv', index_col=['naziv'])

    # create lookup dictionary for ZZZS ID
    zzzsid_map = df.reset_index()[['zzzsSt', 'naziv']].set_index('naziv').to_dict()['zzzsSt']

    missing_zzzsid = {
        # renamed, needed temporary until new .xlsx arepublished with same new names:
        # 'ZDRAVSTVENI DOM TRBOVLJE TRBOVLJE, RUDARSKA CESTA 12': "102320", # was renamed
        # 'MDENT, ZOBOZDRAVSTVENE STORITVE, MIHAJLO FRANGOV S.P.': "7155880",
        # 'DOLINAR- KRESE HERMINA - ZASEBNA OTROŠKA IN ŠOLSKA ORDINACIJA': "8524237",
        #'ZASEBNI ŠOLSKI DISPANZER JELKA HOSTNIK, DR. MED., SPEC. ŠOL. MED.': "", # TODO

        # removed from ZZZS API on 2025-06-02 (retired), but still listed in .xlsx with assigned patients:
        'ERŠTE BOŽENA - ZASEBNA STOMATOLOŠKA ORDINACIJA': 3136510,

        # larger, split providers
        'OSNOVNO ZDRAVSTVO GORENJSKE, OE ZDRAVSTVENI DOM BLED, ZDRAVSTVENI DOM BOHINJ': 'ozgbb',
        'OSNOVNO ZDRAVSTVO GORENJSKE, OE ZDRAVSTVENI DOM JESENICE': 'ozgje',
        'OSNOVNO ZDRAVSTVO GORENJSKE, OE ZDRAVSTVENI DOM KRANJ': 'ozgkr',
        'OSNOVNO ZDRAVSTVO GORENJSKE, OE ZDRAVSTVENI DOM RADOVLJICA': 'ozgra',
        'OSNOVNO ZDRAVSTVO GORENJSKE, OE ZDRAVSTVENI DOM TRŽIČ': 'ozgtr',
        'OSNOVNO ZDRAVSTVO GORENJSKE, OE ZDRAVSTVENI DOM ŠKOFJA LOKA': 'ozgsl',
        'ZD LJUBLJANA - BEŽIGRAD': 'zdlbe',
        'ZD LJUBLJANA - CENTER': 'zdlce',
        'ZD LJUBLJANA - MOSTE - POLJE': 'zdlmp',
        'ZD LJUBLJANA - VIČ - RUDNIK': 'zdlvr',
        'ZD LJUBLJANA - ŠENTVID': 'zdlse',
        'ZD LJUBLJANA - ŠIŠKA': 'zdlsi',
    }
    for key, value in dict(missing_zzzsid).items():
        if not key in zzzsid_map:
            zzzsid_map[key] = value

    return zzzsid_map


def add_zzzs_api_data():
    # apiInstitutions = pd.read_csv('zzzs/institutions-all.csv', index_col=['naziv'])
    apiInstitutions = pd.read_csv('zzzs/institutions-by-category.csv', index_col=['naziv'])
    apiInstitutions['zzzsSt'] = apiInstitutions['zzzsSt'].astype(int).astype(str)

    institutions = pd.read_csv('csv/institutions.csv', index_col=['id_inst'])
    institutions = institutions.merge(apiInstitutions[['zzzsSt','tel','splStran']], how = 'left', left_on = ['name'], right_index=True, suffixes=['', '_api'])
    institutions.index.rename('id_inst', inplace=True)
    institutions.rename(columns={"tel": "phone", "splStran": "website"}, inplace=True)
    colZzzsSt = institutions.pop("zzzsSt")
    institutions.insert(0, colZzzsSt.name, colZzzsSt)

    institutions.to_csv('csv/institutions.csv')


def download_zzzs_xlsx_files():
    # 28.03.2023 - 2025-01-03, Število opredeljenih v ambulantah za neopredeljene (za osebe nad 19 let brez splošnega zdravnika)
    # 28.03.2023, Število opredeljenih v ambulantah za boljšo dostopnost (splošni zdravnik)
    # 28.03.2023, Število opredeljenih pri ginekologih
    # 28.03.2023, Število opredeljenih pri zobozdravnikih
    # 28.03.2023, Število opredeljenih pri splošnih zdravnikih (družinski, otroški oz. šolski zdravniki)
    # 2025-03-06: Število opredeljenih v dodatnih ambulantah (za osebe nad 19 let brez splošnega zdravnika) # prej neopredeljeni
    nameRegex= r".* (zobozdravniki|zdravniki|ginekologi|za boljšo dostopnost|v dodatnih ambulantah).*"

    BaseURL = "https://zavarovanec.zzzs.si/izbira-in-zamenjava-osebnega-zdravnika/seznami-zdravnikov/"    
    page = requests.get(BaseURL)
    page.raise_for_status()
    soup = BeautifulSoup(page.content, "html.parser")
    tableElement = soup.find("table", id="seznamdatotek-1560")
    tableBodyElement = tableElement.find('tbody')

    for tableBodyRowElement in tableBodyElement.find_all('tr'):
        dateCellElement = tableBodyRowElement.find('td')
        dateText=dateCellElement.text.strip()
        atag=tableBodyRowElement.find('a')
        title=atag.text
        print(title)

        match = re.match(nameRegex, title)
        if match == None:
            print(f"Unexpected title '{title}' not matching regex '{nameRegex}'', skipping.")
            # raise
            continue

        date = datetime.datetime.strptime(dateText, '%d.%m.%Y').date()
        group = match.group(1).lower().replace(' ', '-')
        filename = f"{date}_{group}.xlsx"
        destDir = os.path.join("zzzs/", f"{date.year:04}", f"{date.month:02}")
        os.makedirs(destDir, mode = 0o755, exist_ok = True)
        dest = os.path.join(destDir, filename)

        if os.path.exists(dest):
            print(f"    Already downloaded: {dest}")
        else:
            h=atag['href'].strip()
            url=urllib.parse.urljoin(BaseURL,h)

            r = requests.get(url, allow_redirects=True)
            r.raise_for_status()
            ct = r.headers.get('content-type')
            if ct.lower() != "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
                print(f"Unexpected content type '{ct}'.")
                raise

            print(f"    Saving to: {dest}")

            open(dest, 'wb').write(r.content)

def download_zzzs_address_book():
    srcUrl = "http://api.zzzs.si/lokacijeOC/LokacijeZdrDelavcevOC.xlsx"
    print(f'Downloading ZZZS address book from: {srcUrl}')

    r = requests.get(srcUrl, allow_redirects=True)
    r.raise_for_status()
    ct = r.headers.get('content-type')
    if ct.lower() != "application/xlsx" and ct.lower() != "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        print(f"Unexpected content type '{ct}'.")
        raise

    # Excel: "Datum in čas priprave: 13.05.2023 16:33:37"
    # HTTP header: 'Last-Modified': 'Sat, 13 May 2023 14:33:51 GMT'
    ts=email.utils.parsedate_to_datetime(r.headers.get('Last-Modified'))
    print("    HTTP Last Modified: ", ts)
    destDirXlsx = f"zzzs/{ts.year:04}/{ts.month:02}"
    os.makedirs(destDirXlsx, mode = 0o755, exist_ok = True)

    destXlsx = f"{destDirXlsx}/{ts.year:04}-{ts.month:02}-{ts.day:02}_LokacijeZdrDelavcevOC.xlsx"
    print(f"    Saving to: {destXlsx}")
    open(destXlsx, 'wb').write(r.content)

    destCsv = "csv/address-book.csv"
    addressBook = pd.read_excel(io=destXlsx, sheet_name='Podatki', skiprows=5, index_col=None)
    addressBook.rename(inplace=True, columns={
        'Šifra ZZZS dejavnosti':'zzzsTypeId',
        # 'Šifra in naziv dejavnosti s storitvijo':'',
        # 'Šifra in naziv storitve':'',
        'RIZDDZ številka \npogodbenega \nizvajalca':'rizddzInstitutionContractorId',
        'Znanstveni naziv\nosebnega zdravnika':'doctorTitleScientific',
        'RIZDDZ številka izbranega \nosebnega zdravnika':'rizddzDoctorId',
        'Strokovni naziv\nosebnega zdravnika':'doctorTitleProfessional',
        'RIZDDZ številka \nizvajalca':'rizddzInstitutionId',
        'RIZDDZ številka \nlokacije\nizvajalca':'rizddzLocationId',
        'Ulica in hišna \nštevilka lokacije':'address',
        'Naselje lokacije':'city',
        'Poštna številka in \nnaziv pošte lokacije':'post',
        'Telefonska številka':'phone',
        })

    addressBook['zzzsType'] = addressBook['zzzsTypeId'].map(typeid_map)
    addressBook.drop(columns=['Šifra in naziv dejavnosti s storitvijo', 'Šifra in naziv storitve'], inplace=True)
    addressBook.sort_values(by=['rizddzInstitutionContractorId', 'rizddzInstitutionId', 'rizddzLocationId', 'rizddzDoctorId', 'zzzsTypeId', 'zzzsType'], inplace=True)
    addressBook.set_index(['rizddzInstitutionContractorId', 'rizddzInstitutionId', 'rizddzLocationId', 'rizddzDoctorId', 'zzzsTypeId', 'zzzsType'], inplace=True, verify_integrity=False) # sort columns
    print(f"    Saving to: {destCsv}")
    addressBook.to_csv(destCsv, index = True)

def download_zzzs_RIZDDZ():
    baseUrl = "https://api.zzzs.si/"
    page = requests.get(baseUrl + "ZZZS/pao/bpi.nsf/index", allow_redirects=True)
    page.raise_for_status()
    soup = BeautifulSoup(page.content, "html.parser")
    atag = soup.find_all("a", string=re.compile("bpi\.zip"))
    if len(atag) != 1:
        print("Problem finding unique link to bpi.zip")
        raise
    url = baseUrl + atag[0]['href'].strip()
    print(f'Downloading RIZDDZ zip from: {url}')
    r = requests.get(url, allow_redirects=True)
    r.raise_for_status()

    ct = r.headers.get('content-type')
    if ct.lower() != "application/x-zip":
        print(f"Unexpected content type '{ct}'.")
        raise

    cl = int(r.headers.get('content-length'))
    if cl < 300000:
        print(f"Too short content length {cl} bytes.")
        raise

    downloadedZip = ZipFile(BytesIO(r.content))
    if downloadedZip.namelist() != ['BPI.XML']:
        print(f"Unexpected files in zip: {downloadedZip.namelist()}.")
        raise

    file = downloadedZip.open('BPI.XML')
    soup = BeautifulSoup(file, 'html.parser')
    open("zzzs/rizddz.xml", 'wb').write(soup.prettify().encode())


if __name__ == "__main__":
    fname_inst = 'csv/institutions.csv'
    old_hash_inst = sha1sum(fname_inst)
    fname_doctors = 'csv/doctors.csv'
    old_hash_doctors = sha1sum(fname_doctors)

    download_zzzs_xlsx_files()
    download_zzzs_RIZDDZ()
    download_zzzs_address_book()
    get_zzzs_api_data_all()
    get_zzzs_api_data_by_category()
    zzzsid_map = get_zzzs_id_map()
    convert_to_csv(zzzsid_map)
    append_overrides()
    geocode_addresses()
    add_gurs_geodata()
    add_zzzs_api_data()

    write_timestamp_file(fname_inst, old_hash_inst)
    write_timestamp_file(fname_doctors, old_hash_doctors)
