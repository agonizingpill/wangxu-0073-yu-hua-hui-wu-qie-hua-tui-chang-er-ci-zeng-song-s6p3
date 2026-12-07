"""Synthetic post-conference lots and censored display records."""
def seed(conn):
    conn.execute(
        "INSERT INTO retired_arrangements(code,venue,variety,keeping,cleared_at) VALUES "
        "('LOT-SUN','Conference Sun Hall','gerbera','cool','2026-12-01 11:00:00+00'),"
        "('LOT-RAIN','Conference Rain Room','gerbera','cool','2026-12-01 10:00:00+00') ON CONFLICT DO NOTHING"
    )
    for index, hour in enumerate((14,17,20,23,24,26,28,30,32,35,36,38,41,42,44,46,48,50)):
        conn.execute(
            "INSERT INTO appearance_trials(ref,variety,keeping,duration_hours,lost_display) "
            "VALUES (%s,'gerbera','cool',%s,%s) ON CONFLICT DO NOTHING",
            (f"SUN-H-{index+1:02}",hour,index not in {2,6,10,13,16,17}),
        )
