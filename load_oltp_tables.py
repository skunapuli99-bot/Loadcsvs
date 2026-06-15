import pandas as pd
import re
from pathlib import Path
from sqlalchemy import create_engine, text
import traceback

# =====================================================
# CONFIGURATION
# =====================================================

SERVER = ".\\sqlexpress"
DATABASE = "crossbow"

CSV_FOLDER = Path(r"C:\Users\user\Downloads\Compressed\CSVs")

CONNECTION_STRING = (
    f"mssql+pyodbc://@{SERVER}/{DATABASE}"
    "?driver=ODBC+Driver+17+for+SQL+Server"
    "&trusted_connection=yes"
)

engine = create_engine(
    CONNECTION_STRING,
    fast_executemany=True
)

# =====================================================
# GLOBAL REPORT STORAGE
# =====================================================

validation_results = []

# =====================================================
# COMMON SUPPLY CHAIN ACRONYMS
# =====================================================

ABBREVIATIONS = {
    "poid": "po_id",
    "polineid": "po_line_id",
    "asnid": "asn_id",
    "asnlineid": "asn_line_id",
    "skuid": "sku_id",
    "carrierid": "carrier_id",
    "shipmentid": "shipment_id",
    "warehouseid": "warehouse_id",
    "invoiceid": "invoice_id",
    "paymentid": "payment_id",
    "auditid": "audit_id",
    "routeid": "route_id",
    "appointmentid": "appointment_id",
    "eventid": "event_id",
    "accessorialid": "accessorial_id",
    "telemetryid": "telemetry_id",
    "supplierid": "supplier_id",
    "customerid": "customer_id"
}

DELETE_ORDER = [

    "carrier_payments",
    "freight_audit",
    "accessorial_charges",
    "invoices",

    "dock_events",
    "warehouse_appointments",

    "temperature_telemetry",
    "reefer_shipments",

    "route_optimization",
    "tracking_events",
    "shipment_stops",

    "asn_lines",
    "asn_headers",

    "shipments",

    "purchase_order_lines",
    "purchase_orders",

    "skus",
    "warehouses",
    "carriers"
]
LOAD_ORDER = [

    # Master Data
    "carriers",
    "warehouses",
    "skus",

    # Purchasing
    "purchase_orders",
    "purchase_order_lines",

    # Shipments
    "shipments",

    # ASN
    "asn_headers",
    "asn_lines",

    # Transportation
    "shipment_stops",
    "tracking_events",
    "route_optimization",

    # Cold Chain
    "reefer_shipments",
    "temperature_telemetry",

    # Warehouse
    "warehouse_appointments",
    "dock_events",

    # Finance
    "invoices",
    "accessorial_charges",
    "freight_audit",
    "carrier_payments"
]
def clear_tables():

    print("\nDeleting existing data...")

    with engine.begin() as conn:

        for table in DELETE_ORDER:

            try:

                conn.execute(
                    text(f"DELETE FROM {table}")
                )

                print(f"Cleared {table}")

            except Exception as ex:

                print(
                    f"Unable to clear {table}: {ex}"
                )
                
# =====================================================
# COLUMN NORMALIZATION
# =====================================================

def normalize_column(col_name):

    col_name = str(col_name).strip()

    # CarrierID -> Carrier_ID
    col_name = re.sub(
        r'([a-z0-9])([A-Z])',
        r'\1_\2',
        col_name
    )

    col_name = re.sub(
        r'[\s\-]+',
        '_',
        col_name
    )

    col_name = re.sub(
        r'[^a-zA-Z0-9_]',
        '',
        col_name
    )

    col_name = col_name.lower()

    lookup = col_name.replace("_", "")

    if lookup in ABBREVIATIONS:
        return ABBREVIATIONS[lookup]

    return col_name

# =====================================================
# GET TABLE COLUMNS
# =====================================================

def get_sql_columns(table_name):

    sql = """
    SELECT COLUMN_NAME
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = :table_name
    ORDER BY ORDINAL_POSITION
    """

    with engine.connect() as conn:

        rows = conn.execute(
            text(sql),
            {"table_name": table_name}
        ).fetchall()

    return [r[0] for r in rows]

# =====================================================
# BUILD COLUMN MAP
# =====================================================

def build_column_mapping(csv_columns, sql_columns):

    sql_map = {}

    for sql_col in sql_columns:
        sql_map[
            normalize_column(sql_col)
        ] = sql_col

    mapping = {}

    unmatched_csv = []

    unmatched_sql = set(sql_columns)

    for csv_col in csv_columns:

        normalized = normalize_column(csv_col)

        if normalized in sql_map:

            sql_col = sql_map[normalized]

            mapping[csv_col] = sql_col

            unmatched_sql.discard(sql_col)

        else:

            unmatched_csv.append(csv_col)

    return (
        mapping,
        unmatched_csv,
        list(unmatched_sql)
    )

# =====================================================
# VALIDATION REPORT
# =====================================================

def print_validation_report(
    table_name,
    csv_file,
    csv_cols,
    sql_cols,
    mapping,
    unmatched_csv,
    unmatched_sql
):

    status = (
        "PASS"
        if len(unmatched_csv) == 0
        else "FAIL"
    )

    validation_results.append({

        "table": table_name,
        "status": status,
        "matched": len(mapping),
        "csv_cols": len(csv_cols),
        "sql_cols": len(sql_cols)

    })

    print("\n")
    print("=" * 100)
    print(f"VALIDATION REPORT : {table_name}")
    print("=" * 100)

    print(f"CSV File        : {csv_file.name}")
    print(f"CSV Columns     : {len(csv_cols)}")
    print(f"SQL Columns     : {len(sql_cols)}")
    print(f"Matched Columns : {len(mapping)}")

    print("\nCOLUMN MAPPINGS")
    print("-" * 60)

    for src, tgt in sorted(mapping.items()):

        print(
            f"{src:<35} --> {tgt}"
        )

    if unmatched_csv:

        print("\nCSV COLUMNS NOT FOUND IN SQL")
        print("-" * 60)

        for col in unmatched_csv:
            print(col)

    if unmatched_sql:

        print("\nSQL COLUMNS MISSING FROM CSV")
        print("-" * 60)

        for col in unmatched_sql:
            print(col)

    print("\nSTATUS :", status)

# =====================================================
# VALIDATE TABLE
# =====================================================

def validate_table(
    csv_file,
    table_name
):

    df = pd.read_csv(
        csv_file,
        nrows=5
    )

    csv_cols = list(df.columns)

    sql_cols = get_sql_columns(
        table_name
    )

    if not sql_cols:

        print(
            f"\nTable not found: {table_name}"
        )

        return False, {}

    (
        mapping,
        unmatched_csv,
        unmatched_sql

    ) = build_column_mapping(
        csv_cols,
        sql_cols
    )

    print_validation_report(
        table_name,
        csv_file,
        csv_cols,
        sql_cols,
        mapping,
        unmatched_csv,
        unmatched_sql
    )

    return (
        len(unmatched_csv) == 0,
        mapping
    )

def convert_dates(df):

    date_keywords = [
        "date",
        "timestamp",
        "arrival",
        "departure",
        "pickup",
        "delivery"
    ]

    for col in df.columns:

        if any(
            keyword in col.lower()
            for keyword in date_keywords
        ):

            try:

                print(f"Converting date column: {col}")

                df[col] = pd.to_datetime(
                    df[col],
                    errors="coerce"
                )

            except Exception as ex:

                print(
                    f"Unable to convert {col}: {ex}"
                )

    return df

# =====================================================
# LOAD TABLE
# =====================================================

def load_csv(csv_file, table_name):

    valid, mapping = validate_table(
        csv_file,
        table_name
    )

    if not valid:
        print(f"\nSKIPPING LOAD: {table_name}")
        return

    df = pd.read_csv(csv_file)

    df.rename(columns=mapping, inplace=True)

    # Keep only SQL columns
    df = df[list(mapping.values())]
    df = convert_dates(df)

    print(f"\nLoading {table_name}")
    # print(f"Rows: {len(df)}")
    # print(df.head())
    try:

        df.to_sql(
            table_name,
            engine,
            if_exists="append",
            index=False,
            method="multi",
            chunksize=1000
        )

        print(f"Loaded {len(df):,} rows")

        # with engine.connect() as conn:
        #     cnt = conn.execute(
        #         text(f"SELECT COUNT(*) FROM {table_name}")
        #     ).scalar()

        # print(f"ROW COUNT AFTER LOAD = {cnt}")
    except Exception as ex:

        print("\nERROR DURING INSERT")
        print("=" * 80)
        print(type(ex))
        print(str(ex))

        raise
# =====================================================
# SUMMARY REPORT
# =====================================================

def print_summary():

    print("\n")
    print("=" * 100)
    print("OVERALL VALIDATION SUMMARY")
    print("=" * 100)

    passed = 0
    failed = 0

    for row in validation_results:

        print(

            f"{row['table']:<35}"
            f"{row['status']:<10}"
            f"Matched={row['matched']:<5}"
            f"CSV={row['csv_cols']:<5}"
            f"SQL={row['sql_cols']:<5}"

        )

        if row["status"] == "PASS":
            passed += 1
        else:
            failed += 1

    print("\n")
    print(f"Tables Passed : {passed}")
    print(f"Tables Failed : {failed}")

# =====================================================
# MAIN
# =====================================================

def main():

    print("\nStarting CSV Validation & Load")

    clear_tables()

    csv_files = sorted(
        CSV_FOLDER.glob("*.csv")
    )

    for csv_file in sorted(CSV_FOLDER.glob("*.csv")):

        table_name = csv_file.stem

        sql_cols = get_sql_columns(table_name)

        df = pd.read_csv(csv_file, nrows=1)

        csv_cols = list(df.columns)

        mapping, unmatched_csv, unmatched_sql = \
            build_column_mapping(csv_cols, sql_cols)

        print("\n")
        print("="*80)
        print(table_name)

    print("\nCSV EXTRA COLUMNS:")

    for c in unmatched_csv:
        print(c)

    print("\nSQL MISSING COLUMNS:")

    for c in unmatched_sql:
        print(c)

    if not csv_files:

        print(
            f"No CSV files found in {CSV_FOLDER}"
        )

    print("\nStarting Data Load In Dependency Order")

    for table_name in LOAD_ORDER:

        csv_file = CSV_FOLDER / f"{table_name}.csv"

        if not csv_file.exists():

            print(
                f"CSV not found: {csv_file.name}"
            )
            continue

        try:

            load_csv(
                csv_file,
                table_name
            )

        except Exception as ex:

            print("\n")
            print("=" * 100)
            print(
                f"ERROR LOADING {table_name}"
            )
            print("=" * 100)

            print(str(ex))

            traceback.print_exc()

        # print_summary()

        print("\nCompleted")

# =====================================================

if __name__ == "__main__":
    main()