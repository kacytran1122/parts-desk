"""Keep the original gallery output and expose the input to CLIP's last three transformer blocks."""

import sys

import onnx

name = "/vision_model/encoder/layers.8/Add_1_output_0"
model = onnx.load(sys.argv[1])
if name not in {output.name for output in model.graph.output}:
    model.graph.output.append(onnx.helper.make_tensor_value_info(name, onnx.TensorProto.FLOAT, [1, 50, 768]))
    onnx.checker.check_model(model)
    onnx.save(model, sys.argv[1])
