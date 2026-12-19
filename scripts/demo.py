import time
from pathlib import Path
from base64 import b64encode
from urllib.parse import quote
from src.client import call
from src.settings import ROOT
def main():
    state=call("/v1/state")
    if state["mode"]!="mock":
        raise SystemExit("Demo requires Mock")
    images=ROOT/"data"
    def image(name):
        return {"data":b64encode((images/name).read_bytes()).decode()}
    print(call("/v1/gallery/exhibit/"+quote("青铜鼎"),image("ding.png"),True,"PUT"))
    print(call("/v1/recognize/exhibit",image("view.png")))
    print(call("/v1/events",{"text":"它的造型"}))
    print(call("/v1/events",{"text":"去展厅入口"}))
    print(call("/v1/tts/control/cancel",{}))
    time.sleep(.6)
    print(call("/v1/events",{"kind":"speech","text":"你好小宇挥手"}))
if __name__=="__main__":
    main()
