from yolo_uno import *
from pins import *
from lcd1602 import *
from dht20 import *

import asyncio

class Semaphore:
    def __init__(self, value=1):
        if value < 0:
            raise ValueError("ValueError")
        self.value = value
        self.waiting = []

    async def acquire(self):
        if self.value > 0:
            self.value -= 1
            return True

        curr_task = asyncio.current_task() if hasattr(asyncio, 'current_task') else None
        self.waiting.append(curr_task)

        while self.value <= 0:
            await asleep_ms(10)
            if curr_task not in self.waiting:
                break

        self.value -= 1
        return True

    def release(self):
        self.value += 1
        if self.waiting:
            self.waiting.pop(0)

led_D13 = Pins(D13_PIN)
rgb_led_D3 = RGBLed(D3_PIN, 4)
rgb_led_D5 = RGBLed(D5_PIN, 4)
rgb_led_D7 = RGBLed(D7_PIN, 4)

lcd1602 = LCD1602()
dht20 = DHT20()

class SensorData:
    def __init__(self, temperature, humidity, error):
        self.temperature = temperature
        self.humidity = humidity
        self.error = error


queue_heater = []
queue_cooler = []
queue_humidifier = []
queue_lcd = []
MAX_ITEMS = 5

def push_bounded(q, item):
    q.append(item)
    if len(q) > MAX_ITEMS:
        q.pop(0)

sem_heater = Semaphore(0)
sem_cooler = Semaphore(0)
sem_humidifier = Semaphore(0)
sem_lcd = Semaphore(0)

TEMP_SAFE_MAX = 28
TEMP_WARNING_MAX = 32

TEMP_COOLER_THRESHOLD = 30
COOLER_DURATION_MS = 5000

HUMI_THRESHOLD = 50
HUMI_GREEN_MS = 5000
HUMI_YELLOW_MS = 3000
HUMI_RED_MS = 2000

COLOR_OFF = '#000000'
COLOR_GREEN = '#00ff00'
COLOR_ORANGE = '#ffa500'
COLOR_RED = '#ff0000'
COLOR_YELLOW = '#ffff00'


async def task_LED_Blinky():
    while True:
        await asleep_ms(1000)
        led_D13.toggle()


async def task_monitoring():
    while True:
        try:
            t = await dht20.atemperature()
            h = await dht20.ahumidity()
            data = SensorData(t, h, False)
            print("Temp:", t, " Humi:", h)
        except Exception as e:
            data = SensorData(None, None, True)
            print("DHT20 read error:", e)

        push_bounded(queue_heater, data)
        push_bounded(queue_cooler, data)
        push_bounded(queue_humidifier, data)
        push_bounded(queue_lcd, data)

        sem_heater.release()
        sem_cooler.release()
        sem_humidifier.release()
        sem_lcd.release()

        await asleep_ms(5000)


async def task_heater():
    while True:
        await sem_heater.acquire()
        if not queue_heater:
            continue
        data = queue_heater.pop(0)
        if data.error:
            continue

        if data.temperature < TEMP_SAFE_MAX:
            rgb_led_D3.show(0, hex_to_rgb(COLOR_GREEN))
        elif data.temperature < TEMP_WARNING_MAX:
            rgb_led_D3.show(0, hex_to_rgb(COLOR_ORANGE))
        else:
            rgb_led_D3.show(0, hex_to_rgb(COLOR_RED))


async def task_cooler():
    cooler_state = "IDLE"
    while True:
        await sem_cooler.acquire()
        if not queue_cooler:
            continue
        data = queue_cooler.pop(0)
        if data.error:
            continue

        if cooler_state == "IDLE":
            if data.temperature > TEMP_COOLER_THRESHOLD:
                cooler_state = "COOLING"
                rgb_led_D5.show(0, hex_to_rgb(COLOR_GREEN))
                await asleep_ms(COOLER_DURATION_MS)
                cooler_state = "IDLE"
                rgb_led_D5.show(0, hex_to_rgb(COLOR_OFF))
            else:
                rgb_led_D5.show(0, hex_to_rgb(COLOR_OFF))


async def task_humidifier():
    while True:
        await sem_humidifier.acquire()
        if not queue_humidifier:
            continue

        data = queue_humidifier.pop(0)
        if data.error or data.humidity is None:
            continue

        while data.humidity < HUMI_THRESHOLD:
            rgb_led_D7.show(0, hex_to_rgb(COLOR_GREEN))
            await asleep_ms(HUMI_GREEN_MS)

            rgb_led_D7.show(0, hex_to_rgb(COLOR_YELLOW))
            await asleep_ms(HUMI_YELLOW_MS)

            rgb_led_D7.show(0, hex_to_rgb(COLOR_RED))
            await asleep_ms(HUMI_RED_MS)

            freshest_valid_data = None
            while queue_humidifier:
                candidate = queue_humidifier.pop(0)
                if sem_humidifier.value > 0:
                    await sem_humidifier.acquire()

                if not candidate.error and candidate.humidity is not None:
                    freshest_valid_data = candidate

            if freshest_valid_data is not None:
                data = freshest_valid_data
            else:
                break

        rgb_led_D7.show(0, hex_to_rgb(COLOR_OFF))


async def task_LCD_DHT():
    while True:
        await sem_lcd.acquire()
        if not queue_lcd:
            continue
        data = queue_lcd.pop(0)

        lcd1602.clear()
        if data.error:
            lcd1602.show("Sensor error", 0, 0)
        else:
            lcd1602.show("Temperature :" + str(data.temperature), 0, 0)
            lcd1602.show("Humidity :" + str(data.humidity), 1, 0)


async def setup():
    print('App started')

    create_task(task_LED_Blinky())
    create_task(task_monitoring())
    create_task(task_heater())
    create_task(task_cooler())
    create_task(task_humidifier())
    create_task(task_LCD_DHT())

async def main():
    await setup()
    while True:
        await asleep_ms(100)

run_loop(main())