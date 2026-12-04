# Internal Application Load Balancer for /api/internal/*
#
# The service-credential API for satellite platforms (Cerebro) stays off the internet:
# this ALB has no public address, sits in the private subnets and only accepts HTTPS
# from Cerebro's security group. The public ALB answers 404 for the same path.
# It has its own certificate and name (internal.hub.vizzuality.com, resolved by a
# private hosted zone in the VPC), so the resolution of hub.vizzuality.com is untouched.
#
#   Cerebro (SG cerebro-host) → internal ALB (HTTPS/ACM) → EC2 backend:8000
#                                  └── anything else → 404
#
# Apply in two steps (vizzuality.com DNS is not in Route 53):
#   1. tofu apply -var-file=environments/prod.tfvars -target=aws_acm_certificate.internal
#   2. Add the CNAME from `tofu output internal_acm_validation_record` at the DNS provider
#      and wait until the certificate is ISSUED.
#   3. tofu apply -var-file=environments/prod.tfvars (the plan must show only additions
#      plus in-place updates; stop on any destroy or replace).

data "aws_security_group" "cerebro" {
  vpc_id = aws_vpc.main.id

  filter {
    name   = "group-name"
    values = [var.cerebro_security_group_name]
  }
}

resource "aws_acm_certificate" "internal" {
  domain_name       = var.internal_domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }

  tags = {
    Name = "${var.project_name}-internal-cert"
  }
}

# Waits for the hand-added validation CNAME (step 2 above).
resource "aws_acm_certificate_validation" "internal" {
  certificate_arn = aws_acm_certificate.internal.arn
}

resource "aws_lb" "internal" {
  name               = "${var.project_name}-internal-alb"
  internal           = true
  load_balancer_type = "application"
  security_groups    = [aws_security_group.internal_alb.id]
  subnets            = aws_subnet.private[*].id

  enable_deletion_protection = true

  access_logs {
    bucket  = aws_s3_bucket.assets_logs.id
    prefix  = "alb-internal"
    enabled = true
  }

  # ALB validates write access when logging is enabled, so the policy must exist first.
  depends_on = [aws_s3_bucket_policy.assets_logs_https_only]

  tags = {
    Name = "${var.project_name}-internal-alb"
  }
}

# A target group can only belong to one ALB, hence a second one for the backend.
resource "aws_lb_target_group" "backend_internal" {
  name     = "${var.project_name}-backend-internal-tg"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id

  health_check {
    enabled             = true
    healthy_threshold   = 2
    unhealthy_threshold = 3
    timeout             = 5
    interval            = 30
    path                = "/health/live"
    port                = "traffic-port"
    protocol            = "HTTP"
    matcher             = "200"
  }

  tags = {
    Name = "${var.project_name}-backend-internal-tg"
  }
}

resource "aws_lb_target_group_attachment" "backend_internal" {
  target_group_arn = aws_lb_target_group.backend_internal.arn
  target_id        = aws_instance.main.id
  port             = 8000
}

resource "aws_lb_listener" "internal_https" {
  load_balancer_arn = aws_lb.internal.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate_validation.internal.certificate_arn

  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = ""
      status_code  = "404"
    }
  }
}

resource "aws_lb_listener_rule" "internal_api" {
  listener_arn = aws_lb_listener.internal_https.arn
  priority     = 100

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend_internal.arn
  }

  condition {
    path_pattern {
      values = ["/api/internal/*"]
    }
  }
}

resource "aws_route53_zone" "internal" {
  name    = var.internal_domain_name
  comment = "Private name of the internal ALB"

  vpc {
    vpc_id = aws_vpc.main.id
  }

  tags = {
    Name = "${var.project_name}-internal-zone"
  }
}

resource "aws_route53_record" "internal" {
  zone_id = aws_route53_zone.internal.zone_id
  name    = aws_route53_zone.internal.name
  type    = "A"

  alias {
    name                   = aws_lb.internal.dns_name
    zone_id                = aws_lb.internal.zone_id
    evaluate_target_health = true
  }
}
