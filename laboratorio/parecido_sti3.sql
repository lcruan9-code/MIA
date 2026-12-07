-- MySQL dump 10.13  Distrib 5.5.38
USE `sti3teste`;
DROP TABLE IF EXISTS `cross`;
CREATE TABLE `cross` (`id` int(11) NOT NULL, `descricao` varchar(120), `valor` decimal(12,2), PRIMARY KEY (`id`)) ENGINE=InnoDB;
INSERT INTO `cross` VALUES (1,'TESTE A',10.50),(2,'TESTE B',22.00);
DROP TABLE IF EXISTS `produtos`;
CREATE TABLE `produtos` (`id` int(11) NOT NULL, `descricao` varchar(120), `valor` decimal(12,2), PRIMARY KEY (`id`)) ENGINE=InnoDB;
INSERT INTO `produtos` VALUES (1,'TESTE A',10.50),(2,'TESTE B',22.00);
DROP TABLE IF EXISTS `sti3database`;
CREATE TABLE `sti3database` (`id` int(11) NOT NULL, `descricao` varchar(120), `valor` decimal(12,2), PRIMARY KEY (`id`)) ENGINE=InnoDB;
INSERT INTO `sti3database` VALUES (1,'TESTE A',10.50),(2,'TESTE B',22.00);