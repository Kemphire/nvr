from ultralytics import YOLO

model = YOLO("yolo26n.pt")

model.export(format="onnx", quantize=16, nms=False)
