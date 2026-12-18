"""SageMaker Pipeline definition:

    Preprocess -> Train -> Evaluate -> [Gate: evaluation.json gate.passed_int == 1]
                                          |-- yes -> Register model (PendingManualApproval)
                                          |-- no  -> Fail step (model NOT registered)

Requires the SageMaker Python SDK v2 (see requirements-aws.txt).
"""
import os

from sagemaker.inputs import TrainingInput
from sagemaker.model_metrics import MetricsSource, ModelMetrics
from sagemaker.processing import ProcessingInput, ProcessingOutput
from sagemaker.sklearn.estimator import SKLearn
from sagemaker import image_uris
from sagemaker.model import Model
from sagemaker.sklearn.processing import SKLearnProcessor
from sagemaker.workflow.condition_step import ConditionStep
from sagemaker.workflow.conditions import ConditionEquals
from sagemaker.workflow.fail_step import FailStep
from sagemaker.workflow.functions import Join, JsonGet
from sagemaker.workflow.model_step import ModelStep
from sagemaker.workflow.parameters import ParameterFloat, ParameterString
from sagemaker.workflow.pipeline import Pipeline
from sagemaker.workflow.pipeline_context import PipelineSession
from sagemaker.workflow.properties import PropertyFile
from sagemaker.workflow.steps import ProcessingStep, TrainingStep

ML_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ml")
SKLEARN_VERSION = "1.2-1"


def get_pipeline(region, role, bucket, prefix, pipeline_name, model_package_group, train_on_processing=False):
    session = PipelineSession(default_bucket=bucket)
    base = f"s3://{bucket}/{prefix}"

    # ---- Pipeline parameters (visible and overridable per execution) ----
    input_data = ParameterString("InputDataUri", default_value=f"{base}/data/incidents.csv")
    # New accounts often have quota only for small processing types; values are overridable per execution.
    instance_type = ParameterString("ProcessingInstanceType", default_value="ml.t3.medium")
    train_instance_type = ParameterString("TrainingInstanceType", default_value="ml.m5.large")
    min_macro_f1 = ParameterFloat("MinMacroF1", default_value=0.85)
    min_class_recall = ParameterFloat("MinClassRecall", default_value=0.70)
    degrade = ParameterString("DegradeModel", default_value="false")  # gate-failure demo only
    approval_status = ParameterString("ModelApprovalStatus", default_value="PendingManualApproval")

    # ---- 1. Preprocess ----
    processor = SKLearnProcessor(framework_version=SKLEARN_VERSION, role=role, instance_type=instance_type,
                                 instance_count=1, sagemaker_session=session,
                                 base_job_name="incident-preprocess")
    step_pre = ProcessingStep(
        name="Preprocess",
        step_args=processor.run(
            code=os.path.join(ML_DIR, "preprocess.py"),
            inputs=[ProcessingInput(source=input_data, destination="/opt/ml/processing/input")],
            outputs=[ProcessingOutput(output_name=n, source=f"/opt/ml/processing/{n}")
                     for n in ("train", "validation", "test")],
        ),
    )

    # ---- 2. Train ----
    train_s3 = step_pre.properties.ProcessingOutputConfig.Outputs["train"].S3Output.S3Uri
    if train_on_processing:
        # Same train.py, run as a Processing job (for accounts with no CPU training-job quota).
        step_train = ProcessingStep(
            name="Train",
            step_args=processor.run(
                code=os.path.join(ML_DIR, "train.py"),
                inputs=[ProcessingInput(source=train_s3, destination="/opt/ml/processing/train"),
                        ProcessingInput(source=os.path.join(ML_DIR, "inference.py"),
                                        destination="/opt/ml/processing/serving")],
                # no fixed destination: SageMaker writes to a unique per-execution S3 path, so every
                # registered version keeps its own immutable artifact (needed for rollback)
                outputs=[ProcessingOutput(output_name="model", source="/opt/ml/processing/model_tar")],
                arguments=["--train-dir", "/opt/ml/processing/train", "--model-dir", "/tmp/model",
                           "--serving-code", "/opt/ml/processing/serving/inference.py",
                           "--tar-output-dir", "/opt/ml/processing/model_tar", "--degrade", degrade],
            ),
        )
        model_artifact = Join(on="/", values=[
            step_train.properties.ProcessingOutputConfig.Outputs["model"].S3Output.S3Uri, "model.tar.gz"])
    else:
        estimator = SKLearn(entry_point="train.py", source_dir=ML_DIR, framework_version=SKLEARN_VERSION,
                            py_version="py3", role=role, instance_type=train_instance_type, instance_count=1,
                            sagemaker_session=session, base_job_name="incident-train",
                            output_path=f"{base}/models", hyperparameters={"degrade": degrade})
        step_train = TrainingStep(
            name="Train",
            step_args=estimator.fit(inputs={"train": TrainingInput(s3_data=train_s3, content_type="text/csv")}),
        )
        model_artifact = step_train.properties.ModelArtifacts.S3ModelArtifacts

    # ---- 3. Evaluate (computes metrics + gate decision) ----
    evaluation_report = PropertyFile(name="EvaluationReport", output_name="evaluation", path="evaluation.json")
    step_eval = ProcessingStep(
        name="Evaluate",
        step_args=processor.run(
            code=os.path.join(ML_DIR, "evaluate.py"),
            inputs=[
                ProcessingInput(source=model_artifact, destination="/opt/ml/processing/model"),
                ProcessingInput(source=step_pre.properties.ProcessingOutputConfig.Outputs["test"].S3Output.S3Uri,
                                destination="/opt/ml/processing/test"),
            ],
            outputs=[ProcessingOutput(output_name="evaluation", source="/opt/ml/processing/evaluation")],
            arguments=["--min-macro-f1", min_macro_f1.to_string(),
                       "--min-class-recall", min_class_recall.to_string()],
        ),
        property_files=[evaluation_report],
    )

    # ---- 4a. Register (only reached when gate passes) ----
    eval_s3 = Join(on="/", values=[
        step_eval.properties.ProcessingOutputConfig.Outputs["evaluation"].S3Output.S3Uri, "evaluation.json"])
    # inference.py is already inside model.tar.gz (code/), so no repack job is needed at registration.
    model = Model(image_uri=image_uris.retrieve("sklearn", region, version=SKLEARN_VERSION, py_version="py3",
                                                instance_type="ml.m5.large"),
                  model_data=model_artifact, role=role, sagemaker_session=session,
                  env={"SAGEMAKER_PROGRAM": "inference.py", "SAGEMAKER_SUBMIT_DIRECTORY": "/opt/ml/model/code",
                       "SAGEMAKER_CONTAINER_LOG_LEVEL": "20"})
    step_register = ModelStep(
        name="RegisterModel",
        step_args=model.register(
            content_types=["application/json"], response_types=["application/json"],
            inference_instances=["ml.m5.large"], transform_instances=["ml.m5.large"],
            model_package_group_name=model_package_group, approval_status=approval_status,
            model_metrics=ModelMetrics(model_statistics=MetricsSource(s3_uri=eval_s3,
                                                                      content_type="application/json")),
            description="Incident triage classifier (TF-IDF + Logistic Regression)",
        ),
    )

    # ---- 4b. Fail (gate rejected the model) ----
    step_fail = FailStep(
        name="GateFailed",
        error_message=Join(on=" ", values=[
            "Model rejected by evaluation gate. macro_f1 =",
            JsonGet(step_name=step_eval.name, property_file=evaluation_report, json_path="metrics.macro_f1"),
            "min_class_recall =",
            JsonGet(step_name=step_eval.name, property_file=evaluation_report, json_path="metrics.min_class_recall"),
        ]),
    )

    step_gate = ConditionStep(
        name="EvaluationGate",
        conditions=[ConditionEquals(
            left=JsonGet(step_name=step_eval.name, property_file=evaluation_report, json_path="gate.passed_int"),
            right=1)],
        if_steps=[step_register],
        else_steps=[step_fail],
    )

    return Pipeline(
        name=pipeline_name,
        parameters=[input_data, instance_type, train_instance_type, min_macro_f1, min_class_recall, degrade, approval_status],
        steps=[step_pre, step_train, step_eval, step_gate],
        sagemaker_session=session,
    )
