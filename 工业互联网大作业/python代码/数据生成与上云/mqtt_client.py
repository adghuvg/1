import json
import ssl
import time

import paho.mqtt.client as mqtt

from device import Device
from rds_writer import RDSWriter


try:
    from maxcompute_writer import MaxComputeWriter

    mc = MaxComputeWriter()
    print("MaxCompute写入器加载成功")
except ImportError as e:
    print(f"MaxCompute写入器加载失败: {e}")
    mc = None
except Exception as e:
    print(f"MaxCompute写入器初始化失败: {e}")
    mc = None


db = RDSWriter()

HOST = "7730eb83de.st1.iotda-device.cn-east-3.myhuaweicloud.com"
PORT = 8883

CLIENT_ID = "6a46f2f718855b39c52b5286_Machine01_0_0_2026070304"
USERNAME = "6a46f2f718855b39c52b5286_Machine01"
PASSWORD = "033bb591520643d98b59a600b02e2bef293eb7ff1cf25159abbe711340c753c9"

SERVICE_ID = "SmartFactory"
TOPIC = f"$oc/devices/{USERNAME}/sys/properties/report"

device = Device()


def on_connect(client, userdata, flags, rc):
    print("MQTT连接结果:", rc)


def on_publish(client, userdata, mid):
    print("数据上云成功 mid:", mid)


client = mqtt.Client(client_id=CLIENT_ID, protocol=mqtt.MQTTv311)
client.username_pw_set(USERNAME, PASSWORD)

client.tls_set(
    cert_reqs=ssl.CERT_REQUIRED,
    tls_version=ssl.PROTOCOL_TLS_CLIENT
)
client.tls_insecure_set(True)

client.on_connect = on_connect
client.on_publish = on_publish

print("正在连接华为云IoTDA...")
client.connect(HOST, PORT, 60)
client.loop_start()


try:
    while True:
        data = device.generate()

        db.insert(data)

        if mc is not None:
            mc.insert(data)

        payload = {
            "services": [
                {
                    "service_id": SERVICE_ID,
                    "properties": data
                }
            ]
        }
        client.publish(TOPIC, json.dumps(payload))

        print("上传数据：", data)

        time.sleep(1)

except KeyboardInterrupt:
    print("\n程序被中断，正在清理资源...")

finally:
    db.close()

    if mc is not None:
        mc.close()

    print("程序已退出")
