
import onnx

models = {
    "two_wheeler_detector":
        "inference/triton/model_repository/two_wheeler_detector/1/model.onnx",

    "helmet_detector":
        "inference/triton/model_repository/helmet_detector/1/model.onnx",
}

for name, path in models.items():
    model = onnx.load(path)

    print(f"\n========== {name} ==========")

    for tensor in model.graph.input:
        shape = [
            d.dim_value if d.dim_value else d.dim_param
            for d in tensor.type.tensor_type.shape.dim
        ]
        print("INPUT:", tensor.name, shape)

    for tensor in model.graph.output:
        shape = [
            d.dim_value if d.dim_value else d.dim_param
            for d in tensor.type.tensor_type.shape.dim
        ]
        print("OUTPUT:", tensor.name, shape)
