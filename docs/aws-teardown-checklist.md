# AWS Teardown Checklist (Zero-Bill Decommission)

Run this checklist **only after** `scripts/reconcile_aws_gcp.py` reports `"overall_status": "PASS"` and sensors are publishing exclusively to GCP.

## 1. Confirm Zero AWS Traffic
- Confirm `cutover_waves.py --stage wave2_gcp_complete` has moved all 100 sensors (`sensor-001`..`sensor-100`) off AWS IoT Core.
- Confirm AWS SQS (`dezoko-iot-mock-telemetry-queue`, `dezoko-iot-mock-alerts-queue`) has 0 incoming messages.

## 2. Review Destroy Plan & Run `terraform destroy`
```bash
eval "$(aws configure export-credentials --profile dezoko-cairn-proof --format env)"

# Review the destroy plan first
terraform -chdir=infra/aws plan -destroy

# After explicit human approval:
terraform -chdir=infra/aws destroy
```

## 3. Orphaned Resource Verification (Must All Return Empty / Zero)
```bash
eval "$(aws configure export-credentials --profile dezoko-cairn-proof --format env)"
export AWS_REGION=ap-southeast-2

# 1. EC2 instances (running or stopped)
aws ec2 describe-instances --filters "Name=tag:Name,Values=dezoko-iot-mock*" --query "Reservations[].Instances[].InstanceId"

# 2. Elastic IPs & NAT Gateways
aws ec2 describe-addresses --query "Addresses[].AllocationId"
aws ec2 describe-nat-gateways --filter "Name=state,Values=available,pending" --query "NatGateways[].NatGatewayId"

# 3. RDS instances & manual/automated snapshots
aws rds describe-db-instances --query "DBInstances[?starts_with(DBInstanceIdentifier, 'dezoko-iot-mock')].DBInstanceIdentifier"
aws rds describe-db-snapshots --query "DBSnapshots[?starts_with(DBInstanceIdentifier, 'dezoko-iot-mock')].DBSnapshotIdentifier"

# 4. DynamoDB tables, S3 buckets, SQS queues, Lambda functions
aws dynamodb list-tables --query "TableNames[?starts_with(@, 'dezoko-iot-mock')]"
aws s3api list-buckets --query "Buckets[?starts_with(Name, 'dezoko-iot-mock')].Name"
aws sqs list-queues --queue-name-prefix dezoko-iot-mock
aws lambda list-functions --query "Functions[?starts_with(FunctionName, 'dezoko-iot-mock')].FunctionName"

# 5. AWS IoT Core Things & Policies
aws iot list-things --query "things[?starts_with(thingName, 'sensor-')].thingName"
```

## 4. Clean Local Sensitive Files
```bash
rm -rf certs/ infra/aws/terraform.tfvars .env
```

## 5. Evidence for Checkpoint 3
- Save the `terraform destroy` log, the empty orphan-check outputs above, and a screenshot of the AWS Billing dashboard showing \$0 ongoing daily spend.
