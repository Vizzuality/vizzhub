# Host maintenance for the app instance, run through SSM (no SSH, no user_data rebuild).
#
# - Swap: 2 GB swap file so a memory spike (deploy pull + traffic) degrades instead of
#   OOM-killing a container. Applied once by an association; idempotent.
# - OS patching: weekly maintenance window. Amazon Linux 2023 locks dnf to the AMI's
#   release, so `dnf check-update --security` reports nothing; `--releasever=latest` is
#   what actually moves the host forward. Reboots only when the kernel or core libraries
#   changed (exit 194 = SSM reboots and re-runs the script, which then finds nothing to do).
# - SSM agent: excluded from dnf (upgrading it would kill the running command) and kept
#   current by its own association.

resource "aws_cloudwatch_log_group" "ssm_maintenance" {
  name              = "/${var.project_name}/ssm-maintenance"
  retention_in_days = 90

  tags = {
    Name = "${var.project_name}-ssm-maintenance"
  }
}

resource "aws_ssm_document" "swap" {
  name            = "${var.project_name}-ensure-swap"
  document_type   = "Command"
  document_format = "YAML"

  content = <<-DOC
    schemaVersion: "2.2"
    description: Ensure a 2 GB swap file with low swappiness.
    mainSteps:
      - action: aws:runShellScript
        name: ensureSwap
        inputs:
          runCommand:
            - set -euo pipefail
            - |
              if ! swapon --show=NAME --noheadings | grep -qx /swapfile; then
                if [ ! -f /swapfile ]; then
                  dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
                  chmod 600 /swapfile
                  mkswap /swapfile
                fi
                swapon /swapfile
              fi
            - grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
            - echo 'vm.swappiness=10' > /etc/sysctl.d/90-swap.conf
            - sysctl -q -p /etc/sysctl.d/90-swap.conf
            - swapon --show
  DOC
}

resource "aws_ssm_association" "swap" {
  name             = aws_ssm_document.swap.name
  association_name = "${var.project_name}-ensure-swap"

  targets {
    key    = "InstanceIds"
    values = [aws_instance.main.id]
  }
}

resource "aws_ssm_document" "os_patch" {
  name            = "${var.project_name}-os-patch"
  document_type   = "Command"
  document_format = "YAML"

  content = <<-DOC
    schemaVersion: "2.2"
    description: Upgrade Amazon Linux 2023 to the latest release; reboot only if needed.
    mainSteps:
      - action: aws:runShellScript
        name: upgrade
        inputs:
          timeoutSeconds: "3000"
          runCommand:
            - set -euo pipefail
            - dnf upgrade --releasever=latest --exclude=amazon-ssm-agent -y
            - dnf clean packages
            - |
              if ! dnf needs-restarting -r; then
                echo "os_patch_reboot_required"
                exit 194
              fi
            - docker ps --format '{{.Names}} {{.Status}}'
  DOC
}

resource "aws_ssm_maintenance_window" "os_patching" {
  name                       = "${var.project_name}-os-patching"
  schedule                   = "cron(0 4 ? * SUN *)"
  schedule_timezone          = "Europe/Madrid"
  duration                   = 2
  cutoff                     = 1
  allow_unassociated_targets = false
}

resource "aws_ssm_maintenance_window_target" "app_instance" {
  window_id     = aws_ssm_maintenance_window.os_patching.id
  name          = "${var.project_name}-app-instance"
  resource_type = "INSTANCE"

  targets {
    key    = "InstanceIds"
    values = [aws_instance.main.id]
  }
}

resource "aws_ssm_maintenance_window_task" "os_patch" {
  window_id       = aws_ssm_maintenance_window.os_patching.id
  name            = "${var.project_name}-os-patch"
  task_type       = "RUN_COMMAND"
  task_arn        = aws_ssm_document.os_patch.name
  priority        = 1
  max_concurrency = "1"
  max_errors      = "1"

  targets {
    key    = "WindowTargetIds"
    values = [aws_ssm_maintenance_window_target.app_instance.id]
  }

  task_invocation_parameters {
    run_command_parameters {
      timeout_seconds = 600

      cloudwatch_config {
        cloudwatch_log_group_name = aws_cloudwatch_log_group.ssm_maintenance.name
        cloudwatch_output_enabled = true
      }
    }
  }
}

resource "aws_ssm_association" "ssm_agent_update" {
  name                = "AWS-UpdateSSMAgent"
  association_name    = "${var.project_name}-ssm-agent-update"
  schedule_expression = "cron(0 3 ? * SUN *)"

  targets {
    key    = "InstanceIds"
    values = [aws_instance.main.id]
  }
}
