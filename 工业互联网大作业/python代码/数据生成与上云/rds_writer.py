import pymysql


class RDSWriter:

    def __init__(self):

        self.conn = pymysql.connect(
            host="rm-cn-2zd4uo6eg0001y8o.rwlb.rds.aliyuncs.com",
            port=3306,
            user="liurui",
            password="@Acwt20050205",
            database="energy_data",
            charset="utf8"
        )

        self.cursor = self.conn.cursor()

    def insert(self, data):
        try:
            sql = """
            INSERT INTO energy_data
            (
                device_name,
                voltage,
                current,
                power_factor,
                power,
                energy,
                temperature,
                status,
                alarm,
                production,
                carbon,
                timestamp
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """

            values = (
                data.get("device_name"),
                data.get("voltage"),
                data.get("current"),
                data.get("power_factor"),
                data.get("power"),
                data.get("energy"),
                data.get("temperature"),
                data.get("status"),
                data.get("alarm"),
                data.get("production"),
                data.get("carbon"),
                data.get("timestamp")
            )

            self.cursor.execute(sql, values)
            self.conn.commit()

        except Exception as e:
            print("数据库写入失败：", e)
            self.conn.rollback()

    def close(self):
        self.cursor.close()
        self.conn.close()
