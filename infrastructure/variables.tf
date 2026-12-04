# General
variable "project_name" {
  description = "Project name used for resource naming"
  type        = string
  default     = "hub"
}

variable "environment" {
  description = "Environment name (prod, staging, dev)"
  type        = string
  default     = "prod"
}

variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "eu-west-3" # Paris
}

variable "aws_account_id" {
  description = "AWS account ID"
  type        = string
}

variable "aws_profile" {
  description = "AWS CLI profile name"
  type        = string
}

# Network
variable "vpc_cidr" {
  description = "CIDR block for VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "public_subnet_cidrs" {
  description = "CIDR blocks for public subnets (need 2 for ALB)"
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24"]
}

variable "private_subnet_cidrs" {
  description = "CIDR blocks for private subnets (need 2 for RDS)"
  type        = list(string)
  default     = ["10.0.10.0/24", "10.0.11.0/24"]
}

variable "availability_zones" {
  description = "Availability zones to use"
  type        = list(string)
  default     = ["eu-west-3a", "eu-west-3b"]
}

# EC2
variable "ec2_instance_type" {
  description = "EC2 instance type"
  type        = string
  default     = "t3.small"
}

# RDS
variable "rds_instance_class" {
  description = "RDS instance class (db.t3.micro is free tier eligible)"
  type        = string
  default     = "db.t3.micro"
}

variable "rds_allocated_storage" {
  description = "RDS allocated storage in GB"
  type        = number
  default     = 20
}

variable "rds_engine_version" {
  description = "PostgreSQL engine version"
  type        = string
  default     = "16"
}

variable "rds_backup_retention" {
  description = "RDS backup retention period in days"
  type        = number
  default     = 7
}

# Domain
variable "domain_name" {
  description = "Domain name for the application"
  type        = string
  default     = "hub.vizzuality.com"
}

variable "playbook_domain_name" {
  description = "Domain name for the playbook static site (served via CloudFront)"
  type        = string
  default     = "playbook.vizzuality.com"
}

# GitHub OIDC
variable "github_org" {
  description = "GitHub organization name"
  type        = string
}

variable "github_repo" {
  description = "GitHub repository name"
  type        = string
}

# Cerebro
variable "cerebro_egress_cidr" {
  description = "Cerebro's Elastic IP in CIDR form (e.g. x.x.x.x/32). Empty keeps /api/internal/* closed to everyone."
  type        = string
  default     = ""

  validation {
    condition = var.cerebro_egress_cidr == "" || (
      can(regex("^\\d{1,3}(\\.\\d{1,3}){3}/32$", var.cerebro_egress_cidr)) &&
      can(cidrhost(var.cerebro_egress_cidr, 0))
    )
    error_message = "cerebro_egress_cidr must be empty or a single IPv4 address as /32, such as 203.0.113.10/32."
  }
}

# Monitoring
variable "alarm_email" {
  description = "Email address for CloudWatch alarms (optional)"
  type        = string
  default     = ""
}

# =============================================================================
# Secrets
# =============================================================================

# GitHub
variable "github_token" {
  description = "Leave unset: the GitHub provider then reads GITHUB_TOKEN, e.g. GITHUB_TOKEN=$(gh auth token)"
  type        = string
  sensitive   = true
  default     = null
}
