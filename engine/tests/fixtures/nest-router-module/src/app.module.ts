import { Module } from '@nestjs/common';
import { RouterModule } from '@nestjs/core';
import { AdminModule, UsersModule } from './modules';

@Module({
  imports: [
    AdminModule,
    RouterModule.register([
      { path: 'admin', module: AdminModule, children: [{ path: 'people', module: UsersModule }] },
    ]),
  ],
})
export class AppModule {}
