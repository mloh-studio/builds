from datetime import date

from pyspark.pipelines.testing import TestPipeline, test_spark

test_pipeline = TestPipeline.active()

COLUMNS = (
    "booking_update_id BIGINT, booking_id BIGINT, user_id BIGINT, property_id BIGINT, "
    "check_in DATE, check_out DATE, guests_count INT, total_amount DECIMAL(12,2), "
    "status STRING, created_at TIMESTAMP, updated_at TIMESTAMP, _loaded_at TIMESTAMP"
)

LATE = 7
SAME_TIME = 8
OUT_OF_ORDER = 9
CANCELLED_AFTER_MONTH_END = 10

_results = {}


def use_pipeline_settings(spark):
    # A test update does not get the pipeline's configuration, so the SQL's
    # ${bronze_schema}, ${silver_schema} and ${gold_schema} would be empty.
    pipeline_default_schema = spark.conf.get("pipelines.schema")
    bundle_prefix = pipeline_default_schema.removesuffix("_silver")
    for layer in ("bronze", "silver", "gold"):
        spark.conf.set(f"{layer}_schema", f"{bundle_prefix}_{layer}")


def table(spark, layer, name):
    return f"{spark.conf.get('pipelines.catalog')}.{spark.conf.get(f'{layer}_schema')}.{name}"


def change(update_id, booking_id, status, updated_at, arrived):
    return (
        f"({update_id}, {booking_id}, 1, 1, DATE'2026-12-20', DATE'2026-12-22', 2, 100, "
        f"'{status}', TIMESTAMP'2026-11-01 09:00:00', TIMESTAMP'{updated_at}', "
        f"TIMESTAMP'2026-12-09 12:00:00' + make_interval(0, 0, 0, 0, 0, 0, {arrived}))"
    )


# Tests in one run share streaming state, so the source table is loaded once and the
# pipeline runs once.
def run_once(spark):
    if _results:
        return _results
    use_pipeline_settings(spark)
    source = table(spark, "silver", "booking_updates_clean")
    spark.sql(f"CREATE TABLE {source} ({COLUMNS})")
    changes = [
        change(2, LATE, "cancelled", "2026-12-05 10:00:00", arrived=0),
        change(1, LATE, "confirmed", "2026-12-03 10:00:00", arrived=1),
        change(12, SAME_TIME, "cancelled", "2026-12-05 10:00:00", arrived=2),
        change(11, SAME_TIME, "confirmed", "2026-12-05 10:00:00", arrived=3),
        change(23, OUT_OF_ORDER, "cancelled", "2026-12-06 10:00:00", arrived=4),
        change(21, OUT_OF_ORDER, "pending", "2026-12-04 10:00:00", arrived=5),
        change(22, OUT_OF_ORDER, "confirmed", "2026-12-05 10:00:00", arrived=6),
        change(31, CANCELLED_AFTER_MONTH_END, "pending", "2026-11-10 10:00:00", arrived=7),
        change(32, CANCELLED_AFTER_MONTH_END, "confirmed", "2026-11-20 10:00:00", arrived=8),
        change(33, CANCELLED_AFTER_MONTH_END, "cancelled", "2026-12-02 10:00:00", arrived=9),
    ]
    spark.sql(f"INSERT INTO {source} VALUES {', '.join(changes)}")
    bookings = table(spark, "silver", "bookings")
    history = table(spark, "silver", "booking_history")
    month_end = table(spark, "gold", "month_end_bookings")
    status = test_pipeline.run(spark, {bookings, history, month_end})
    assert status.is_success, f"{status.error_class}: {status.error_message}"
    _results["bookings"] = spark.table(bookings).collect()
    _results["history"] = spark.table(history).orderBy("__START_AT").collect()
    _results["month_end"] = spark.table(month_end).collect()
    return _results


def test_late_update_does_not_overwrite_a_newer_one(test_spark):
    rows = [r for r in run_once(test_spark)["bookings"] if r.booking_id == LATE]
    assert [r.status for r in rows] == ["cancelled"]


def test_same_timestamp_is_settled_by_update_id(test_spark):
    rows = [r for r in run_once(test_spark)["bookings"] if r.booking_id == SAME_TIME]
    assert [r.status for r in rows] == ["cancelled"]


def test_history_has_one_open_version_when_changes_arrive_out_of_order(test_spark):
    rows = [r for r in run_once(test_spark)["history"] if r.booking_id == OUT_OF_ORDER]
    assert [r.status for r in rows] == ["pending", "confirmed", "cancelled"]
    assert [r["__END_AT"] is None for r in rows] == [False, False, True]
    assert rows[0]["__END_AT"] == rows[1]["__START_AT"]
    assert rows[1]["__END_AT"] == rows[2]["__START_AT"]


def test_month_end_counts_a_booking_as_it_stood_that_day(test_spark):
    rows = [r for r in run_once(test_spark)["month_end"] if r.month_end == date(2026, 11, 30)]
    assert [(r.status, r.bookings) for r in rows] == [("confirmed", 1)]
