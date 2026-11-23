import { Module } from '@nestjs/common';
import * as controllers from './controllers';
import { UsersController } from './users.controller';

@Module({ controllers: Object.values(controllers) })
export class AdminModule {}

@Module({ controllers: [UsersController] })
export class UsersModule {}
