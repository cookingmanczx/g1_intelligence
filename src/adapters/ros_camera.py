"""Run with Humble system Python. Read-only ROS graph inputs; loopback HTTP output."""
import argparse
import base64
import json
import os
import time
import urllib.request
import rclpy
from cv_bridge import CvBridge
import cv2
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image

class Camera(Node):
    def __init__(self,args):
        super().__init__("g1_intelligence_camera_reader")
        self.bridge=CvBridge()
        self.info=None
        self.after=0.
        self.create_subscription(CameraInfo,args.info,self.on_info,qos_profile_sensor_data)
        self.create_subscription(Image,args.image,self.on_frame,qos_profile_sensor_data)
    def on_info(self,msg):
        self.info=(msg.width,msg.height,msg.header.frame_id)
    def on_frame(self,msg):
        if time.monotonic()<self.after or self.info!=(msg.width,msg.height,msg.header.frame_id):
            return
        self.after=time.monotonic()+1
        try:
            ok,buf=cv2.imencode(".jpg",self.bridge.imgmsg_to_cv2(msg,"bgr8"))
            if not ok:
                return
            body=json.dumps({"data":base64.b64encode(buf).decode(),"session":"ros-camera"}).encode()
            req=urllib.request.Request("http://127.0.0.1:"+os.getenv("G1_PORT","8765")+"/v1/recognize/exhibit",body,
                headers={"Content-Type":"application/json","Authorization":"Bearer "+os.environ["G1_OPERATOR_TOKEN"]})
            with urllib.request.urlopen(req,timeout=2) as response:
                self.get_logger().info("exhibit="+str(json.load(response)["id"]))
        except Exception as e:
            self.get_logger().warning(type(e).__name__)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--image",required=True)
    p.add_argument("--info",required=True)
    args=p.parse_args()
    rclpy.init()
    node=Camera(args)
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
