"""One authorized ROS image sample; no publication, no discovery assumption."""
import argparse,os,time,json,sys
from media import private_path,save_bytes

def main():
 p=argparse.ArgumentParser();p.add_argument('--topic',required=True);p.add_argument('--type',choices=['raw','compressed'],required=True);p.add_argument('--output',default='private/g1_ros_image.jpg');p.add_argument('--consent',action='store_true');p.add_argument('--seconds',type=float,default=10);a=p.parse_args()
 if not a.consent or not 1<=a.seconds<=30:p.error('explicit consent; 1..30 seconds')
 if os.environ.get('ROS_DOMAIN_ID')!='0' or os.environ.get('ROS_LOCALHOST_ONLY')!='0':p.error('Confirmed real-domain read-only environment required')
 import rclpy,cv2
 from rclpy.node import Node
 from rclpy.qos import qos_profile_sensor_data
 from sensor_msgs.msg import Image,CompressedImage
 from cv_bridge import CvBridge
 out=private_path(a.output)
 if out.exists():raise FileExistsError(out)
 rclpy.init(args=[]);n=Node('g1_b_image_sample');bridge=CvBridge();last={};error=[]
 def cb(msg):
  try:
   stamp=msg.header.stamp.sec+msg.header.stamp.nanosec/1e9;age=n.get_clock().now().nanoseconds/1e9-stamp
   if stamp<=0 or not -.05<=age<=1:raise ValueError('image stale/clock mismatch')
   img=bridge.imgmsg_to_cv2(msg,desired_encoding='bgr8') if a.type=='raw' else bridge.compressed_imgmsg_to_cv2(msg,desired_encoding='bgr8')
   if img is None or not img.size:raise ValueError('empty frame')
   ok,enc=cv2.imencode('.jpg',img)
   if not ok:raise ValueError('encode failed')
   last.update(jpeg=enc.tobytes(),width=int(img.shape[1]),height=int(img.shape[0]),stamp=stamp,frame=msg.header.frame_id)
  except Exception as e:error[:]=[str(e)]
 n.create_subscription(Image if a.type=='raw' else CompressedImage,a.topic,cb,qos_profile_sensor_data)
 try:
  end=time.monotonic()+a.seconds
  while not last and time.monotonic()<end:rclpy.spin_once(n,timeout_sec=.1)
  if not last:raise RuntimeError('No fresh valid frame: '+str(error))
  save_bytes(out,last.pop('jpeg'));print(json.dumps({**last,'file':str(out),'topic':a.topic},ensure_ascii=False));return 0
 finally:n.destroy_node();rclpy.try_shutdown()
if __name__=='__main__':
 try:raise SystemExit(main())
 except Exception as e:print('NOT_READY:',str(e),file=sys.stderr);raise SystemExit(1)
