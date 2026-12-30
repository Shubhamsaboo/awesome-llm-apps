"""A column's name decides whether it is read as an identifier, as a date or as neither."""

import pandas as pd
import pytest

from column_kinds import column_kind, read_dates

DATES = [
    "date", "Date", "DATE", "dates", "order_date", "OrderDate", "orderDate", "ORDER_DATE", "Order Date",
    "order-date", "order.date", "orderdate", "ORDERDATE", "l_shipdate", "HIREDATE", "InvoiceDate",
    "date_added", "dateCreated", "Date of Birth", "date_of_birth", "datetime", "DateTime", "date_time",
    "tpep_pickup_datetime", "signupdate", "closedate", "releasedate", "from_date", "to_date",
    "order_date_max", "order_date_2", "date1", "Date.1", "count_date", "last_count_date", "date_needed_by",
    "updated_at", "updatedAt", "UpdatedAt", "UPDATED_AT", "Updated At", "updated_on", "update_time",
    "created_at", "createdAt", "CreatedOn", "ModifiedOn", "deleted_at", "published_at", "last_seen_at",
    "Paid at", "Fulfilled at",
    "updated", "Updated", "update", "last_update", "Last Updated", "validated", "dated",
    "timestamp", "Timestamp", "TimeStamp", "time_stamp", "event_timestamp", "eventtimestamp",
    "id_issue_date", "zip_updated_at", "id_date", "daTe", "jobcandidate",
]

IDENTIFIERS = [
    "id", "ID", "Id", "customer_id", "customerID", "CustomerID", "customerId", "CustomerId", "Customer ID",
    "customer-id", "user.id", "CUSTOMER_ID", "student_id", "employee_id", "product_id", "id.1",
    "customer_id_2", "candidate_id", "update_id", "date_id", "updated_id", "order_date_id",
    "identifier", "uuid", "session_uuid", "guid", "zip", "Zip", "ZIP", "zip5", "zip_code", "ZipCode",
    "zipCode", "Zip Code", "zipcode", "postcode", "post_code", "postal_code", "PostalCode", "Postal Code",
    "sku", "SKU", "product_sku", "ssn", "SSN", "account_number", "AccountNumber", "account_no", "acct_num",
    "id_number", "ID Number", "Student ID Number", "id_no",
]

OTHERS = [
    "candidate", "Candidate", "candidates", "candidate_name", "candidate_phone", "job_candidate",
    "JobCandidate", "mandate", "dateline",
    "date_count", "update_count", "updates_count", "date_total", "num_dates", "n_dates", "number_of_dates",
    "count_of_updates",
    "is_updated", "has_end_date", "is_date", "was_updated", "date_flag", "update_flag",
    "updated_by", "UpdatedBy", "last_updated_by", "validated_by", "update_type", "date_format", "date_range",
    "update_status", "date_source", "update_notes", "update_version", "date_key", "DateKey", "date_code",
    "id_count", "zip_distance", "id_type", "zip_region", "paid", "bid", "valid", "covid", "grid",
    "amount_paid", "customerid", "userid", "customer_ids", "is_valid_id", "has_zip", "count_customer_id",
    "count_id", "num_ids", "n_customer_id",
    "page_number", "row_number", "week_number", "order_number", "status_code", "country_code",
    "located_at", "based_on", "priced_at", "created_by", "created", "modified", "time", "Time",
    "start_time", "name", "total", "group", "Region", "visits", "2024", 2024, "", None,
]

# Headers of published datasets and exports: (dates, identifiers, a sample of the rest).
PUBLISHED = {
    "Superstore": (
        ["Order Date", "Ship Date"],
        ["Row ID", "Order ID", "Customer ID", "Postal Code", "Product ID"],
        ["Ship Mode", "Customer Name", "Sales", "Quantity", "Discount", "Profit"],
    ),
    "Online Retail": (["InvoiceDate"], ["CustomerID"], ["InvoiceNo", "StockCode", "Quantity", "UnitPrice"]),
    "Northwind orders": (
        ["OrderDate", "RequiredDate", "ShippedDate"],
        ["OrderID", "CustomerID", "EmployeeID", "ShipPostalCode"],
        ["ShipVia", "Freight", "ShipName"],
    ),
    "Sakila": (
        ["rental_date", "return_date", "payment_date", "last_update"],
        ["rental_id", "inventory_id", "customer_id", "staff_id"],
        ["amount", "first_name"],
    ),
    "MovieLens": (["timestamp"], ["userId", "movieId"], ["rating"]),
    "TPC-H": (["o_orderdate", "l_shipdate", "l_commitdate", "l_receiptdate"], [], ["o_orderkey", "o_totalprice"]),
    "New York taxi": (
        ["tpep_pickup_datetime", "tpep_dropoff_datetime"],
        ["VendorID", "RatecodeID", "PULocationID"],
        ["passenger_count", "trip_distance", "store_and_fwd_flag", "total_amount"],
    ),
    "Salesforce": (
        ["CloseDate", "CreatedDate", "LastModifiedDate"],
        ["Id", "AccountId", "OwnerId"],
        ["IsClosed", "StageName", "Amount"],
    ),
    "Shopify orders": (
        ["Paid at", "Fulfilled at", "Created at", "Cancelled at"],
        ["Id", "Billing Zip", "Shipping Zip", "Lineitem sku"],
        ["Lineitem quantity", "Financial Status", "Total"],
    ),
    "Jira": (["Updated", "Due Date"], ["Issue id"], ["Issue key", "Created", "Summary"]),
    "AdventureWorks": (
        ["OrderDate", "DueDate", "ModifiedDate"],
        ["SalesOrderID", "AccountNumber", "TerritoryID"],
        ["DateKey", "OrderDateKey", "OnlineOrderFlag", "SalesOrderNumber", "TotalDue"],
    ),
}


@pytest.mark.parametrize("name", DATES)
def test_date_names(name):
    assert column_kind(name) == "date"


@pytest.mark.parametrize("name", IDENTIFIERS)
def test_identifier_names(name):
    assert column_kind(name) == "identifier"


@pytest.mark.parametrize("name", OTHERS)
def test_other_names(name):
    assert column_kind(name) is None


@pytest.mark.parametrize("source", PUBLISHED)
def test_published_headers(source):
    dates, identifiers, others = PUBLISHED[source]
    assert [name for name in dates + identifiers + others if column_kind(name) == "date"] == dates
    assert [name for name in dates + identifiers + others if column_kind(name) == "identifier"] == identifiers


@pytest.mark.parametrize(
    "values",
    [
        ["yes", "no"],
        ["Pending", "TBD"],
        ["Ana Silva", "Bo Chen"],
        [True, False],
        [3, 5],
        [202511, 202512],
        [20241231, 20250101],
        [45000.0, None],
        [1704067200, 1704153600],
    ],
)
def test_columns_without_dates_are_returned_unchanged(values):
    column = pd.Series(values)
    assert read_dates(column) is column


@pytest.mark.parametrize("values", [["2025-01-05"] + ["Pending"] * 10, ["Pending"] * 10 + ["2025-01-05"]])
def test_one_date_makes_a_date_column(values):
    dates = read_dates(pd.Series(values))
    assert dates.dropna().tolist() == [pd.Timestamp("2025-01-05")]
    assert dates.isna().sum() == 10


@pytest.mark.parametrize("values", [[], [None, None], [float("nan")]])
def test_empty_columns_become_empty_date_columns(values):
    dates = read_dates(pd.Series(values, dtype=object if not values else None))
    assert pd.api.types.is_datetime64_any_dtype(dates) and dates.isna().all()


def test_dates_from_excel_stay_dates():
    column = pd.Series([pd.Timestamp("2025-01-05"), pd.NaT])
    assert read_dates(column).equals(column)
