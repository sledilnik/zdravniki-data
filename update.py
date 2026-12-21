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
import sheet2csv
import hashlib,time
from dotenv import load_dotenv
from zipfile import ZipFile
from io import BytesIO
import email.utils

load_dotenv()
GOOGLE_API_KEY = os.environ["GOOGLE_API_KEY"]
SHEET_OVERRIDES = "1gsIkUsvO-2_atHTsU9UcH2q69Js9PuvskTbtuY3eEWQ"
RANGE_OVERRIDES = "Overrides!A1:AA"

type_map = {
    'SPLOŠNA DEJAVNOST - SPLOŠNA AMBULANTA': 'gp',
    'Splošna dejavnost - splošna ambulanta': 'gp',
    'Amb. specializanta družinske medicine': 'gp',
    'AMB. SPECIALIZANTA DRUŽINSKE MEDICINE': 'gp',
    'Splošna ambulanta - dodatno 0,5 DMS': 'gp',
    # 'SPLOŠNA AMB. - BOLJŠA DOSTOPNOST DO IOZ': 'gp-x',
    'SPLOŠNA AMB. - BOLJŠA DOSTOPNOST DO IOZ': 'gp-x',
    'SPLOŠNA AMBULANTA - DODATNA AMBULANTA': 'gp-f',
    'SPLOŠNA AMB. ZA NEOPREDELJENE ZAV. OSEBE': 'gp-f', 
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

historical_zzzs_groups = {
    "zdravniki",
    "zobozdravniki",
    "ginekologi",
    "za-boljšo-dostopnost",
    "za-neopredeljene",
    "v-dodatnih-ambulantah",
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
        df['doctor'] = df['doctor'].str.strip().replace(r'\s+', ' ', regex=True)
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


def map_accepts_value(value):
    if pd.isna(value):
        return None
    value = str(value).strip().upper()
    if value in accepts_map:
        return accepts_map[value]
    if value.startswith('DA'):
        return 'y'
    if value.startswith('NE'):
        return 'n'
    return None


def parse_zzzs_file(filename: str, group: str, zzzsid_map):
    xls = pd.ExcelFile(filename)
    if group == "zdravniki" and "Splošna dejavnost" in xls.sheet_names:
        sheet = "Splošna dejavnost"
        skipr = 3
    elif "Podatki" in xls.sheet_names:
        sheet = "Podatki"
        skipr = 9
    elif "List1" in xls.sheet_names:
        sheet = "List1"
        skipr = 5
    else:
        sheet = xls.sheet_names[0]
        skipr = 9

    df = pd.read_excel(io=filename, sheet_name=sheet, skiprows=skipr).dropna(how='all')

    if group in {"v-dodatnih-ambulantah", "za-neopredeljene"}:
        if len(df.columns) == 8:
            df.columns = ['unit', 'institutionID', 'name', 'address', 'city', 'typeID', 'type', 'load']
            df.drop(columns=['institutionID', 'typeID'], inplace=True)
            df['doctor'] = 'Dodatna ambulanta' if group == "v-dodatnih-ambulantah" else 'Ambulanta za neopredeljene'
            df['availability'] = None
            df['accepts'] = 'DA'
        else:
            raise ValueError(f"Unsupported {group} source columns in {filename}: count={len(df.columns)}")
    elif len(df.columns) == 12 and 'Naziv izpostave sedeža izvajalca' in df.columns:
        df.columns = ['unitCode', 'unit', 'institutionID', 'name', 'doctorID', 'doctor', 'typeID', 'type', 'accepts', 'availability', 'load', 'specialization']
        df['address'] = ''
        df['city'] = ''
        df.drop(columns=['unitCode', 'institutionID', 'doctorID', 'typeID', 'specialization'], inplace=True)
    elif len(df.columns) in {12, 13, 14, 16}:
        df = df.iloc[:, :12]
        metric_columns = (
            ['availability', 'load', 'accepts']
            if str(df.columns[9]).strip().startswith('Obseg zaposlitve')
            else ['accepts', 'availability', 'load']
        )
        df.columns = ['unit', 'institutionID', 'name', 'address', 'city', 'doctorID', 'doctor', 'typeID', 'type', *metric_columns]
        df.drop(columns=['institutionID', 'doctorID', 'typeID'], inplace=True)
    elif len(df.columns) == 9:
        df.columns = ['unit', 'name', 'address', 'city', 'doctor', 'type', 'availability', 'load', 'accepts']
    else:
        raise ValueError(f"Unsupported source columns in {filename}: count={len(df.columns)}")

    df['doctor'] = df['doctor'].astype(str).str.title().str.strip().replace(r'\s+', ' ', regex=True)
    df['type'] = df['type'].astype(str).str.strip().map(type_map)
    df['accepts'] = df['accepts'].apply(map_accepts_value)
    df['name'] = df['name'].astype(str).str.strip()
    df['address'] = df['address'].astype(str).str.strip()
    df['city'] = df['city'].astype(str).str.strip()
    df['unit'] = df['unit'].astype(str).str.strip()
    df['zzzsid'] = df['name'].map(zzzsid_map)
    df = df.reindex(['doctor', 'type', 'zzzsid', 'accepts', 'availability', 'load', 'name', 'address', 'city', 'unit'], axis='columns')

    return df


def aggregate_historical_stats(df: pd.DataFrame, group_cols: list[str]):
    grouped = (
        df.groupby(group_cols, dropna=False)
        .agg(
            doctor_count=('doctor', 'size'),
            doctors_accepting=('accepts', lambda s: (s == 'y').sum()),
            doctors_not_accepting=('accepts', lambda s: (s == 'n').sum()),
            availability_count=('availability', lambda s: s.notna().sum()),
            availability_sum=('availability', lambda s: s.sum(min_count=1)),
            availability_min=('availability', 'min'),
            availability_max=('availability', 'max'),
            load_count=('load', lambda s: s.notna().sum()),
            load_sum=('load', lambda s: s.sum(min_count=1)),
            load_min=('load', 'min'),
            load_max=('load', 'max'),
        )
        .reset_index()
    )

    grouped['availability_avg'] = grouped['availability_sum'] / grouped['availability_count']
    grouped['load_avg'] = grouped['load_sum'] / grouped['load_count']

    return grouped


def extract_historical_data(zzzsid_map):
    source_file = 'csv/stats-historical-source.csv'
    processed_files_manifest = 'csv/stats-historical-processed-files.csv'
    source_cols = [
        'date', 'type', 'region', 'municipality', 'doctor_count',
        'doctors_accepting', 'doctors_not_accepting',
        'availability_count', 'availability_sum', 'availability_min', 'availability_max',
        'load_count', 'load_sum', 'load_min', 'load_max',
        'source_file'
    ]

    xlsx_files = sorted(glob.glob("zzzs/????/??/????-??-??_*.xlsx"))
    xlsx_files = [filename for filename in xlsx_files if os.path.basename(filename).split('_', 1)[1].replace('.xlsx', '') in historical_zzzs_groups]

    if os.path.exists(source_file):
        historical_source = pd.read_csv(source_file, keep_default_na=False, low_memory=False)
        parsed_files = set(historical_source['source_file'].unique())
    else:
        historical_source = pd.DataFrame(columns=source_cols)
        parsed_files = set()

    if os.path.exists(processed_files_manifest):
        processed_files_df = pd.read_csv(processed_files_manifest)
        parsed_files.update(processed_files_df['source_file'].dropna().astype(str).unique())
    else:
        processed_files_df = pd.DataFrame(columns=['source_file'])

    municipality_map = pd.read_csv('gurs/addresses.csv', usecols=['postZZZS', 'addressZZZS', 'municipality'], dtype=str)
    municipality_map['postZZZS'] = municipality_map['postZZZS'].fillna('').str.strip().str.upper()
    municipality_map['addressZZZS'] = municipality_map['addressZZZS'].fillna('').str.strip().str.upper()
    municipality_map.drop_duplicates(inplace=True)

    new_rows = []
    new_files = [filename for filename in xlsx_files if os.path.relpath(filename, 'zzzs') not in parsed_files]
    print(f"Historical extraction pending files: {len(new_files)}")
    for idx, filename in enumerate(new_files, start=1):
        if idx == 1 or idx % 100 == 0 or idx == len(new_files):
            print(f"  Processing historical file {idx}/{len(new_files)}: {filename}")
        source_id = os.path.relpath(filename, 'zzzs')
        processed_files_df.loc[len(processed_files_df)] = [source_id]

        basename = os.path.basename(filename)
        date = basename.split('_', 1)[0]
        group = basename.split('_', 1)[1].replace('.xlsx', '')

        df = parse_zzzs_file(filename=filename, group=group, zzzsid_map=zzzsid_map)
        df = df.loc[df['type'].notna()].copy()
        df['availability'] = pd.to_numeric(df['availability'], errors='coerce')
        df['load'] = pd.to_numeric(df['load'], errors='coerce')
        df['date'] = date
        df['region'] = df['unit']
        df['postZZZS'] = df['city'].str.upper()
        df['addressZZZS'] = df['address'].str.upper()
        df = df.merge(municipality_map, how='left', on=['postZZZS', 'addressZZZS'])
        df['municipality'] = df['municipality'].fillna('???')

        file_stats = aggregate_historical_stats(df, ['date', 'type', 'region', 'municipality'])
        file_stats['source_file'] = source_id
        new_rows.append(file_stats)

    if new_rows:
        historical_source = pd.concat([historical_source, *new_rows], ignore_index=True)

    if not historical_source.empty:
        historical_source = historical_source[source_cols]
        historical_source.sort_values(by=['date', 'type', 'region', 'municipality', 'source_file'], inplace=True)
        historical_source.to_csv(source_file, index=False)
    else:
        pd.DataFrame(columns=source_cols).to_csv(source_file, index=False)

    processed_files_df.drop_duplicates(inplace=True)
    processed_files_df.sort_values(by=['source_file'], inplace=True)
    processed_files_df.to_csv(processed_files_manifest, index=False)

    if historical_source.empty:
        return

    historical_source['doctor_count'] = pd.to_numeric(historical_source['doctor_count'], errors='coerce').fillna(0)
    historical_source['doctors_accepting'] = pd.to_numeric(historical_source['doctors_accepting'], errors='coerce').fillna(0)
    historical_source['doctors_not_accepting'] = pd.to_numeric(historical_source['doctors_not_accepting'], errors='coerce').fillna(0)
    historical_source['availability_count'] = pd.to_numeric(historical_source['availability_count'], errors='coerce').fillna(0)
    historical_source['availability_sum'] = pd.to_numeric(historical_source['availability_sum'], errors='coerce')
    historical_source['availability_min'] = pd.to_numeric(historical_source['availability_min'], errors='coerce')
    historical_source['availability_max'] = pd.to_numeric(historical_source['availability_max'], errors='coerce')
    historical_source['load_count'] = pd.to_numeric(historical_source['load_count'], errors='coerce').fillna(0)
    historical_source['load_sum'] = pd.to_numeric(historical_source['load_sum'], errors='coerce')
    historical_source['load_min'] = pd.to_numeric(historical_source['load_min'], errors='coerce')
    historical_source['load_max'] = pd.to_numeric(historical_source['load_max'], errors='coerce')

    def combine_historical_stats(group_cols: list[str], output_file: str):
        combined = (
            historical_source.groupby(group_cols, dropna=False)
            .agg(
                doctor_count=('doctor_count', 'sum'),
                doctors_accepting=('doctors_accepting', 'sum'),
                doctors_not_accepting=('doctors_not_accepting', 'sum'),
                availability_count=('availability_count', 'sum'),
                availability_sum=('availability_sum', lambda s: s.sum(min_count=1)),
                availability_min=('availability_min', 'min'),
                availability_max=('availability_max', 'max'),
                load_count=('load_count', 'sum'),
                load_sum=('load_sum', lambda s: s.sum(min_count=1)),
                load_min=('load_min', 'min'),
                load_max=('load_max', 'max'),
            )
            .reset_index()
        )
        combined['availability_avg'] = combined['availability_sum'] / combined['availability_count']
        combined['load_avg'] = combined['load_sum'] / combined['load_count']
        combined.sort_values(by=group_cols, inplace=True)
        combined.to_csv(output_file, index=False)

    combine_historical_stats(
        ['date', 'type', 'region', 'municipality'],
        'csv/stats-historical-by-type-region-municipality.csv',
    )
    combine_historical_stats(
        ['date', 'type', 'region'],
        'csv/stats-historical-by-type-region.csv',
    )
    combine_historical_stats(
        ['date', 'type', 'municipality'],
        'csv/stats-historical-by-type-municipality.csv',
    )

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

    try:
        subprocess.run(["geocode", "csv", "--in", "gurs/addresses-zzzs.csv", "--out", "gurs/addresses.csv", "--zipCol", "1", "--addressCol", "2", "--appendAll"])
    except FileNotFoundError:
        print("geocode not found, skipping.")

    addresses = pd.read_csv('csv/doctors.csv', usecols=['post', 'address', 'city']).rename(columns={'post':'postOver', 'address':'addressOver', 'city':'cityOver'}).dropna(subset=['postOver','addressOver'])
    addresses.sort_values(by=['postOver', 'addressOver', 'cityOver'], inplace=True)
    addresses.drop_duplicates(inplace=True)
    addresses.set_index(['postOver', 'addressOver', 'cityOver'], inplace=True)
    addresses.to_csv('gurs/addresses-overrides.csv')

    try:
        subprocess.run(["geocode", "csv", "--in", "gurs/addresses-overrides.csv", "--out", "gurs/addresses-overrides-geocoded.csv", "--zipCol", "1", "--addressCol", "2", "--cityCol", "3", "--appendAll"])
    except FileNotFoundError:
        print("geocode not found, skipping.")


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
    extract_historical_data(zzzsid_map)

    write_timestamp_file(fname_inst, old_hash_inst)
    write_timestamp_file(fname_doctors, old_hash_doctors)
