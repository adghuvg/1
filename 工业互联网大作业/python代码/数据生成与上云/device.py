import random
import time
from datetime import datetime


class Device:

    def __init__(self):

        self.device_name = "Machine01"

        self.energy = 0.0

        self.production = 0

        self.carbon_factor = 0.785

        self.start_time = time.time()

    def generate(self):

        # =========================
        # 当前真实电脑时间
        # =========================
        now = datetime.now()

        hour = now.hour

        time_str = now.strftime("%Y-%m-%d %H:%M:%S")

        timestamp = int(time.time() * 1000)

        runtime = int(time.time() - self.start_time)

        # =========================
        # 工厂运行状态逻辑
        # =========================

        if 8 <= hour < 12 or 13 <= hour < 18:

            status = "Running"

            voltage = random.uniform(379, 381)

            current = random.uniform(18, 22)

            power_factor = random.uniform(0.94, 0.99)

            temperature = random.uniform(35, 42)

            self.production += random.randint(1, 2)

        elif 12 <= hour < 13:

            status = "Standby"

            voltage = random.uniform(379, 381)

            current = random.uniform(2, 4)

            power_factor = random.uniform(0.70, 0.85)

            temperature = random.uniform(30, 35)

        else:

            status = "Stop"

            voltage = 380

            current = 0

            power_factor = 0

            temperature = random.uniform(24, 30)

        # =========================
        # 功率计算
        # =========================
        power = 1.732 * voltage * current * power_factor / 1000

        alarm = False

        # =========================
        # 异常模拟（仅运行时）
        # =========================
        if status == "Running":

            cycle = runtime % 90

            if cycle < 20:

                current *= 1.4

                temperature += 15

                power = 1.732 * voltage * current * power_factor / 1000

                status = "Alarm"

                alarm = True

        # =========================
        # 累计能耗
        # =========================
        self.energy += power / 3600

        # =========================
        # 碳排放
        # =========================
        carbon = self.energy * self.carbon_factor

        # =========================
        # 返回数据（IoTDA标准）
        # =========================
        return {

            "device_name": self.device_name,

            "voltage": round(voltage, 2),

            "current": round(current, 2),

            "power_factor": round(power_factor, 2),

            "power": round(power, 2),

            "energy": round(self.energy, 3),

            "temperature": round(temperature, 1),

            "status": status,

            "alarm": alarm,

            "production": self.production,

            "carbon": round(carbon, 3),

            # ✔ 工业标准时间（必须）
            "timestamp": timestamp,

            # ✔ 人类可读时间（用于调试/日志）
            "time": time_str
        }


# =========================
# 测试代码
# =========================
if __name__ == "__main__":

    device = Device()

    print("开始生成设备数据...\n")

    while True:

        data = device.generate()

        print(data)

        time.sleep(1)