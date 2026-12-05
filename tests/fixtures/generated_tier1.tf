# __generated__ by Terraform
# Please review these resources and move them into your main configuration files.

# __generated__ by Terraform from "vpc-0aaa1111"
resource "aws_vpc" "prod" {
  assign_generated_ipv6_cidr_block     = false
  cidr_block                           = "10.0.0.0/16"
  enable_dns_hostnames                 = true
  enable_dns_support                   = true
  enable_network_address_usage_metrics = false
  instance_tenancy                     = "default"
  ipv4_ipam_pool_id                    = null
  ipv4_netmask_length                  = null
  ipv6_cidr_block                      = null
  ipv6_cidr_block_network_border_group = null
  ipv6_ipam_pool_id                    = null
  ipv6_netmask_length                  = 0
  region                               = "us-east-1"
  tags = {
    Name = "prod"
  }
  tags_all = {
    Name = "prod"
  }
}

# __generated__ by Terraform from "subnet-0bbb2222"
resource "aws_subnet" "prod_public_a" {
  assign_ipv6_address_on_creation                = false
  availability_zone                              = "us-east-1a"
  availability_zone_id                           = "use1-az1"
  cidr_block                                     = "10.0.1.0/24"
  customer_owned_ipv4_pool                       = null
  enable_dns64                                   = false
  ipv6_cidr_block                                = null
  map_public_ip_on_launch                        = true
  outpost_arn                                    = null
  private_dns_hostname_type_on_launch            = "ip-name"
  tags = {
    Name = "prod-public-a"
  }
  tags_all = {
    Name = "prod-public-a"
  }
  vpc_id = "vpc-0aaa1111"
}

# __generated__ by Terraform from "igw-0ccc3333"
resource "aws_internet_gateway" "prod_igw" {
  tags = {
    Name = "prod-igw"
  }
  tags_all = {
    Name = "prod-igw"
  }
  vpc_id = "vpc-0aaa1111"
}

# __generated__ by Terraform from "rtb-0ddd4444"
resource "aws_route_table" "prod_public" {
  propagating_vgws = []
  route = [{
    carrier_gateway_id         = ""
    cidr_block                 = "0.0.0.0/0"
    core_network_arn           = ""
    destination_prefix_list_id = ""
    egress_only_gateway_id     = ""
    gateway_id                 = "igw-0ccc3333"
    ipv6_cidr_block            = ""
    local_gateway_id           = ""
    nat_gateway_id             = ""
    network_interface_id       = ""
    odb_network_arn            = ""
    transit_gateway_id         = ""
    vpc_endpoint_id            = ""
    vpc_peering_connection_id  = ""
  }]
  tags = {
    Name = "prod-public"
  }
  tags_all = {
    Name = "prod-public"
  }
  vpc_id = "vpc-0aaa1111"
}

# __generated__ by Terraform from "subnet-0bbb2222/rtb-0ddd4444"
resource "aws_route_table_association" "prod_public_prod_public_a" {
  gateway_id     = null
  route_table_id = "rtb-0ddd4444"
  subnet_id      = "subnet-0bbb2222"
}

# __generated__ by Terraform from "sg-0eee5555"
resource "aws_security_group" "web" {
  description = "web tier - allows \"https\""
  egress = [{
    cidr_blocks      = ["0.0.0.0/0"]
    description      = ""
    from_port        = 0
    ipv6_cidr_blocks = []
    prefix_list_ids  = []
    protocol         = "-1"
    security_groups  = []
    self             = false
    to_port          = 0
  }]
  ingress = [{
    cidr_blocks      = []
    description      = "from app"
    from_port        = 443
    ipv6_cidr_blocks = []
    prefix_list_ids  = []
    protocol         = "tcp"
    security_groups  = ["sg-0fff6666"]
    self             = false
    to_port          = 443
  }]
  name                   = "web"
  name_prefix            = null
  revoke_rules_on_delete = null
  tags                   = {}
  tags_all               = {}
  vpc_id                 = "vpc-0aaa1111"
}

# __generated__ by Terraform from "sg-0fff6666"
resource "aws_security_group" "app" {
  description = <<-EOT
    app tier
    referencia "sg-0eee5555" no texto
  EOT
  egress      = []
  ingress = [{
    cidr_blocks      = []
    description      = "from web"
    from_port        = 8080
    ipv6_cidr_blocks = []
    prefix_list_ids  = []
    protocol         = "tcp"
    security_groups  = ["sg-0eee5555", "sg-0fff6666"]
    self             = false
    to_port          = 8080
  }]
  name     = "app"
  tags     = {}
  tags_all = {}
  vpc_id   = "vpc-0aaa1111"
}

# __generated__ by Terraform from "vpn-0aaa7777"
resource "aws_vpn_connection" "office" {
  customer_gateway_id   = "cgw-0abc"
  static_routes_only    = true
  tunnel1_preshared_key = null # sensitive
  type                  = "ipsec.1"
  vpn_gateway_id        = "vgw-0abc"
}
