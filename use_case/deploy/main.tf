# The cloud pieces around the app as they actually exist: one Lightsail VM,
# a static address (the TMS vendor allowlists it), and two open ports.
# Written to describe and rebuild the server, not yet applied (state would
# need a remote backend before it is).

variable "region"        { default = "us-west-2" }
variable "instance_name" { }                  # no default: forces a choice
variable "my_ssh_cidr"   { }                  # my home address, never committed

provider "aws" { region = var.region }

resource "aws_lightsail_instance" "app" {
  name              = var.instance_name
  availability_zone = "${var.region}a"
  blueprint_id      = "ubuntu_24_04"
  bundle_id         = "micro_3_0"            # 1 GB, 40 GB disk, the $7 plan; confirm: aws lightsail get-instance --query instance.bundleId
  # No secrets here: .env files are copied by hand after build, so a rebuilt
  # box cannot read mail or call the TMS until someone gives it credentials.
}

resource "aws_lightsail_static_ip" "app" {
  name = "${var.instance_name}-ip"
}

resource "aws_lightsail_static_ip_attachment" "app" {
  static_ip_name = aws_lightsail_static_ip.app.name
  instance_name  = aws_lightsail_instance.app.name
}

resource "aws_lightsail_instance_public_ports" "app" {
  instance_name = aws_lightsail_instance.app.name
  port_info {
    protocol  = "tcp"
    from_port = 443
    to_port   = 443
  }
  port_info {
    protocol  = "tcp"
    from_port = 80
    to_port   = 80                         # certbot renewals and the HTTPS redirect
  }
  port_info {
    protocol  = "tcp"
    from_port = 22
    to_port   = 22
    cidrs     = [var.my_ssh_cidr]
  }
}

output "static_ip" { value = aws_lightsail_static_ip.app.ip_address }
