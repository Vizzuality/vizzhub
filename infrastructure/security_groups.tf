# Security Group - ALB
resource "aws_security_group" "alb" {
  name        = "${var.project_name}-alb-sg"
  description = "Security group for Application Load Balancer"
  vpc_id      = aws_vpc.main.id

  # HTTPS from anywhere
  ingress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  # HTTP from anywhere (redirects to HTTPS)
  ingress {
    description = "HTTP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  # Outbound: allow all (needed to reach EC2 target groups)
  egress {
    description = "All outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-alb-sg"
  }
}

# Security Group - Cerebro host
# Owned here so the internal ALB can reference it; Cerebro's infra attaches it to its host
# with a data lookup by name and must not create it. Rules are separate resources so a
# satellite can add its own egress rules without fighting this file.
# No inbound rule: operators connect through SSM only.
resource "aws_security_group" "cerebro_host" {
  name        = var.cerebro_security_group_name
  description = "Cerebro host: no inbound, outbound HTTP and HTTPS only"
  vpc_id      = aws_vpc.main.id

  tags = {
    Name = var.cerebro_security_group_name
  }
}

# GitHub, Anthropic, Slack, the AWS endpoints, package registries and the internal ALB
resource "aws_vpc_security_group_egress_rule" "cerebro_https" {
  security_group_id = aws_security_group.cerebro_host.id
  description       = "HTTPS"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

# Ubuntu package mirrors
resource "aws_vpc_security_group_egress_rule" "cerebro_http" {
  security_group_id = aws_security_group.cerebro_host.id
  description       = "HTTP"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

# Security Group - Internal ALB (/api/internal/* for Cerebro)
resource "aws_security_group" "internal_alb" {
  name        = "${var.project_name}-internal-alb-sg"
  description = "Security group for the internal Application Load Balancer"
  vpc_id      = aws_vpc.main.id

  # HTTPS from Cerebro's host only
  ingress {
    description     = "HTTPS from Cerebro"
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    security_groups = [aws_security_group.cerebro_host.id]
  }

  # Outbound: backend port inside the VPC (a reference to the EC2 SG would form a cycle)
  egress {
    description = "Backend in VPC"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  tags = {
    Name = "${var.project_name}-internal-alb-sg"
  }
}

# Security Group - EC2
resource "aws_security_group" "ec2" {
  name        = "${var.project_name}-ec2-sg"
  description = "Security group for EC2 instance"
  vpc_id      = aws_vpc.main.id

  # Backend from ALB
  ingress {
    description     = "Backend from ALB"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  # Frontend from ALB
  ingress {
    description     = "Frontend from ALB"
    from_port       = 5173
    to_port         = 5173
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  # Backend from the internal ALB (/api/internal/*)
  ingress {
    description     = "Backend from internal ALB"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.internal_alb.id]
  }

  # No SSH - admin via SSM only

  # Outbound: allow all (needed for ECR, Secrets Manager, etc.)
  egress {
    description = "All outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-ec2-sg"
  }
}

# Security Group - RDS
resource "aws_security_group" "rds" {
  name        = "${var.project_name}-rds-sg"
  description = "Security group for RDS instance"
  vpc_id      = aws_vpc.main.id

  # PostgreSQL from EC2 only (reference SG, not CIDR)
  ingress {
    description     = "PostgreSQL from EC2"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.ec2.id]
  }

  # Outbound: allow all (AWS default, explicit for clarity)
  egress {
    description = "All outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-rds-sg"
  }
}
