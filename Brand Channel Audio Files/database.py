import mysql.connector
from datetime import datetime, timedelta, time
from dateutil.relativedelta import relativedelta

from config import DB_CONFIG, PHONE_NUMBER_IDS


def fetch_records(start_date, end_date, selected_ids):

    today = datetime.now().date()
    minimum_date = today - relativedelta(months=3)

    # Validate date range
    if not minimum_date <= start_date <= end_date <= today:
        raise ValueError(
            "Please select dates within the last 3 months."
        )

    # Validate selected channels
    if not selected_ids:
        raise ValueError(
            "Select at least one WhatsApp channel."
        )

    if not set(selected_ids).issubset(set(PHONE_NUMBER_IDS)):
        raise ValueError(
            "Invalid Phone Number ID selected."
        )

    # Current day + previous 6 calendar days
    cutoff = today - timedelta(days=6)

    start_dt = datetime.combine(start_date, time.min)

    end_dt = datetime.combine(
        end_date + timedelta(days=1),
        time.min
    )

    placeholders = ", ".join(["%s"] * len(selected_ids))

    # SQL query builder
    def build_query(table_name):

        return f"""
            SELECT DISTINCT
                c.mobile_num,
                c.phone_number_id,
                COALESCE(
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.SurveyId')),
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.SurveyID')),
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.surveyId')),
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.surveyiD')),
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.surveyid')),
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.SURVEYID'))
) AS surveyid,

COALESCE(
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.Brand')),
    JSON_UNQUOTE(JSON_EXTRACT(CONVERT(m.user_data USING utf8), '$.brandName'))
) AS brandName,

JSON_UNQUOTE(JSON_EXTRACT(CAST(c.msg AS CHAR CHARACTER SET utf8mb4),'$.userMsg.mediaMessage.mediaId')) AS media_id

            FROM {table_name} c

            INNER JOIN wa_message_cdr m
                ON m.uuid = c.trans_id

            WHERE c.type = 'IN'
              AND m.template_name LIKE '%feedback%'
              AND c.msg_type = 'audio'
              AND c.received_time >= %s
              AND c.received_time < %s
              AND c.phone_number_id IN ({placeholders})
        """

    records = []

    conn = mysql.connector.connect(**DB_CONFIG)

    try:
        cursor = conn.cursor(dictionary=True)

        try:

            # Fetch historical records from backup table
            if start_date < cutoff:

                backup_end = min(
                    end_dt,
                    datetime.combine(cutoff, time.min)
                )

                cursor.execute(
                    build_query("wa_user_chat_cdr_bkp"),
                    (start_dt, backup_end, *selected_ids)
                )

                records.extend(cursor.fetchall())

            # Fetch recent records from main table
            if end_date >= cutoff:

                main_start = max(
                    start_dt,
                    datetime.combine(cutoff, time.min)
                )

                cursor.execute(
                    build_query("wa_user_chat_cdr"),
                    (main_start, end_dt, *selected_ids)
                )

                records.extend(cursor.fetchall())

        finally:
            cursor.close()

    finally:
        conn.close()

    # Remove duplicate audio records
    unique_records = {}

    for record in records:

        media_id = record.get("media_id")

        if not media_id or media_id == "null":
            continue

        key = (
            str(record["phone_number_id"]),
            str(record["mobile_num"]),
            str(record["surveyid"]),
            str(record["brandName"]),
            str(media_id)
        )

        unique_records[key] = record

    return list(unique_records.values())